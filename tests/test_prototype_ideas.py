"""A saved Radar idea is a frozen observation, not a live query or a simulated playtest."""
from contextlib import closing
from datetime import timedelta
import json

import pytest
from fastapi.testclient import TestClient

from app.analytics.segments import set_segments
from app.database.db import get_db_connection, init_db
from tests.conftest import make_record


URL = '/api/intelligence/ideas'
PLAN = dict(kind='prototype', hypothesis='Shorter tutorial', metric='Completion (%)', direction='gte',
            target=80, effort=4)
TEST = dict(kind='playtest', variant='A', runs=10, value=70, notes='Three restarts')
GO = dict(kind='continue', reason='Test a simpler version')
STOP = dict(kind='stop', reason='Insufficient time')


@pytest.fixture()
def client(insert, today):
    from app.main import app
    insert([make_record('a', 2 + age * 12, today - timedelta(days=age), title='Merge', country=country)
            for age in (0, 1) for country in ('us', 'vn')])
    return TestClient(app)


def radar_idea(client, today, **filters):
    params = dict(target_date=today.isoformat(), include_opportunities=True, **filters)
    plan = {'capacity': 4, 'estimates': {'unrelated': 55}, 'mechanic_estimates': {'Merge': 3}}
    data = client.post('/api/signals/research-picks', params=params, json=plan).json()
    card, = data['opportunities']['items']
    return dict(target_date=today.isoformat(), plan=plan, displayed=card, mechanic=card['mechanic'], **filters)


def change(client, idea, event, expected=200):
    response = client.post(f"{URL}/{idea['id']}/events", json=dict(version=idea['version'], **event))
    assert response.status_code == expected, response.text
    if expected == 200:
        updated = response.json()
        assert updated['version'] == idea['version'] + 1 and updated['stage'] == event['kind']
        assert updated['history'][:-1] == idea['history']
        return updated


def test_idea_preserves_scope_score_and_history_when_radar_changes(client, today):
    assert client.get(URL).json() == []
    source = radar_idea(client, today, country='vn', signal='surge')
    response = client.post(URL, json=source).json()
    idea = response['idea']
    assert response['created'] and idea['stage'] == 'idea' and not idea['history']
    assert idea['country'] == 'vn' and idea['signal'] == 'surge'
    snapshot = idea['snapshot']
    assert snapshot['score'] == source['displayed']['score'] == sum(snapshot['score_breakdown'].values())
    assert snapshot['capacity'] == 4 and snapshot['effort'] == 3
    assert snapshot['references'][0]['country'] == 'vn' and snapshot['references'][0]['origin'] == 'title'
    assert 'unrelated' not in str(idea)
    updated = change(client, idea, PLAN)
    set_segments('a', ['Idle'], [])
    init_db()
    assert client.post(URL, json=source).json() == {'created': False, 'idea': updated}
    assert client.get(f"{URL}/{idea['id']}").json() == updated
    row, = client.get(URL).json()
    assert row['stage'] == 'prototype' and row['version'] == 1
    assert 'snapshot' not in row and 'history' not in row


def test_saved_radar_freezes_dated_ranks_labels_and_five_day_plan(client, today, insert):
    insert([make_record('a', rank, today - timedelta(days=age), country='vn', title='Merge')
            for age, rank in [(7, 35), (6, 27), (2, 22)]])
    source = radar_idea(client, today, country='vn', signal='surge')
    card = source['displayed']
    idea = client.post(URL, json=source).json()['idea']
    saved = idea['snapshot']
    assert saved['rank_dates'] == [(today - timedelta(days=d)).isoformat() for d in range(7, -1, -1)]
    game, = saved['references']
    assert game['week_rank'] == 35 and game['ranks'] == [27, None, None, None, 22, 14, 2]
    assert game['mechanics'] == ['Merge'] and game['evidence'] == card['references'][0]['evidence']
    assert game['evidence'][0]['quote'] == 'Merge'
    assert 'effort' not in game and 'unrelated' not in str(saved)
    assert len(saved['five_day_plan']['days']) == 5
    for key in ('five_day_plan', 'scope', 'unity_template', 'density', 'week_compared', 'week_rising'):
        assert saved[key] == card[key]
    # A later backfill and reclassification must not change the original gaps or labels.
    insert([make_record('a', 24, today - timedelta(days=3), country='vn', title='Merge')])
    set_segments('a', ['Idle'], [])
    assert client.get(f"{URL}/{idea['id']}").json()['snapshot'] == saved
    assert change(client, idea, PLAN)['snapshot'] == saved


def test_legacy_radar_snapshot_can_be_reopened_and_used_without_backfilling(client, today):
    source = radar_idea(client, today)
    idea = client.post(URL, json=source).json()['idea']
    saved = idea['snapshot']
    for key in ('rank_dates', 'density', 'five_day_plan', 'unity_template'):
        saved.pop(key)
    for game in saved['references']:
        for key in ('ranks', 'week_rank', 'streak', 'markets', 'mechanics', 'evidence'):
            game.pop(key)
    with closing(get_db_connection()) as conn, conn:
        conn.execute('UPDATE prototype_ideas SET snapshot_json=? WHERE id=?', (json.dumps(saved), idea['id']))
    init_db()
    assert client.post(URL, json=source).json() == {'created': False, 'idea': idea}
    assert client.get(f"{URL}/{idea['id']}/gdd").status_code == 200
    assert change(client, idea, PLAN)['snapshot'] == saved


def test_save_rejects_changed_or_missing_sources_and_keeps_independent_filters(client, today):
    source = radar_idea(client, today)
    assert client.post(URL, json=dict(source, target_date='0001-01-07')).status_code == 422
    fake = dict(source['displayed'], score=100)
    assert client.post(URL, json=dict(source, displayed=fake)).status_code == 409
    assert client.post(URL, json=dict(source, curated_only=True)).status_code == 409
    assert client.post(URL, json=dict(source, country='jp')).status_code == 409
    set_segments('a', ['Merge'], [])
    assert client.post(URL, json=source).status_code == 409
    assert client.get(URL).json() == []
    for filters in [{}, {'country': 'us'}, {'signal': 'surge'}, {'curated_only': True}]:
        assert client.post(URL, json=radar_idea(client, today, **filters)).json()['created']
    assert len(client.get(URL).json()) == 4


def test_trials_are_scoped_to_the_current_round_and_decisions_are_manual(client, today):
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    change(client, idea, TEST, 409)
    change(client, idea, GO, 409)
    chosen = change(client, idea, PLAN)
    change(client, chosen, GO, 409)
    a = change(client, chosen, TEST)
    assert a['history'][-1]['met'] is False
    b = change(client, a, dict(TEST, variant='B', value=80))
    assert b['history'][-1]['met'] is True
    decision = change(client, b, GO)
    change(client, decision, STOP, 409)
    change(client, decision, TEST, 409)
    second = change(client, decision, dict(PLAN, metric='Time (s)', direction='lte', target=9.5))
    change(client, second, GO, 409)
    slow = change(client, second, dict(TEST, value=9.6))
    assert slow['history'][-1]['met'] is False
    fast = change(client, slow, dict(TEST, value=9.5))
    assert fast['history'][-1]['met'] is True
    stopped = change(client, fast, STOP)
    assert stopped['history'][-1]['reason'] == STOP['reason']
    assert stopped['snapshot'] == idea['snapshot']
    assert [e['version'] for e in stopped['history']] == list(range(1, 9))


def test_stale_tabs_cannot_change_another_revision_and_early_stop_can_be_reopened(client, today):
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    stopped = change(client, idea, STOP)
    change(client, idea, PLAN, 409)
    reopened = change(client, stopped, PLAN)
    replacement = change(client, reopened, dict(PLAN, target=95))
    change(client, reopened, TEST, 409)
    assert client.get(f"{URL}/{idea['id']}").json() == replacement
    assert client.get(f'{URL}/999').status_code == 404
    assert client.post(f'{URL}/999/events', json=dict(PLAN, version=0)).status_code == 404


def test_invalid_inputs_do_not_create_history(client, today):
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    for invalid in (dict(PLAN, target='NaN'), dict(PLAN, effort=0), dict(PLAN, metric='   '),
                    dict(PLAN, direction='other'), dict(PLAN, hypothesis=''), dict(STOP, reason=' '),
                    dict(TEST, runs=0), dict(TEST, value='Infinity'), dict(TEST, variant='   '),
                    dict(TEST, met=True), dict(kind='unknown')):
        change(client, idea, invalid, 422)
    assert client.get(f"{URL}/{idea['id']}").json() == idea


def save_actuals(client, idea, plan_version, effort, cost, revision=0, expected=200):
    payload = dict(revision=revision, actual_effort=effort, actual_cost=cost)
    response = client.put(f"{URL}/{idea['id']}/actuals/{plan_version}", json=payload)
    assert response.status_code == expected, response.text
    return response.json()


def test_performance_counts_tested_rounds_not_ab_results_or_decisions(client, today):
    url = f'{URL}/performance'
    empty = client.get(url).json()
    assert not empty['items'] and empty['total']['rate'] is None
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    assert client.get(url).json() == empty
    # One failed and one successful measurement represent a single successful round.
    for event in [PLAN, TEST, dict(TEST, variant='B', value=80, runs=20), STOP, PLAN, TEST, GO, PLAN, STOP]:
        idea = change(client, idea, event)
    assert [r['met'] for r in idea['rounds']] == [True, False, None]
    assert [r['plan_version'] for r in idea['rounds']] == [1, 5, 8]
    report = client.get(url).json()
    assert report['items'] == [dict(mechanic='Merge', **report['total'])]
    total = report['total']
    assert total['ideas'] == 1 and total['rounds'] == 3 and total['runs'] == 40
    assert total['tested'] == 2 and total['met'] == 1 and total['rate'] == 50
    assert total['effort']['actual'] is None and total['cost']['delta'] is None


def test_costs_use_only_matching_pairs_and_can_correct_previous_rounds(client, today):
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    for event in [dict(PLAN, planned_cost='0.10'), TEST, STOP, dict(PLAN, effort=6, planned_cost='0.20'),
                  PLAN, dict(PLAN, planned_cost=999)]:
        idea = change(client, idea, event)
    first = save_actuals(client, idea, 1, '4.75', '0.30')
    assert first['effort'] == dict(planned=4, actual=4.75, delta=0.75, delta_pct=18.8)
    assert first['cost'] == dict(planned=0.1, actual=0.3, delta=0.2, delta_pct=200)
    save_actuals(client, idea, 4, 3.25, 0)
    save_actuals(client, idea, 5, None, 500)  # No cost estimate on that round.
    init_db()
    saved = client.get(f"{URL}/{idea['id']}").json()
    assert saved['history'] == idea['history'] and saved['stage'] == 'prototype'
    assert saved['rounds'][0] == first and saved['rounds'][2]['cost']['actual'] == 500
    totals = client.get(f'{URL}/performance').json()['total']
    assert totals['effort'] == dict(paired=2, over=1, planned=10, actual=8, delta=-2, delta_pct=-20)
    assert totals['cost'] == dict(paired=2, over=1, planned=0.3, actual=0.3, delta=0, delta_pct=0)
    amended = save_actuals(client, idea, 1, 0, None, revision=1)
    assert amended['revision'] == 2 and amended['effort']['delta_pct'] == -100
    save_actuals(client, idea, 1, 7, 90, revision=1, expected=409)
    totals = client.get(f'{URL}/performance').json()['total']
    assert totals['cost']['paired'] == 1 and totals['cost']['actual'] == 0
    assert totals['effort']['paired'] == 2 and totals['effort']['actual'] == 3.25
    assert totals['effort']['over'] == 0


def test_zero_budget_and_rejected_expenses(client, today):
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    for amount in [-1, 'NaN', '1.001', '1000000000']:
        change(client, idea, dict(PLAN, planned_cost=amount), 422)
    chosen = change(client, idea, dict(PLAN, planned_cost=0))
    tested = change(client, chosen, TEST)
    for effort, cost in [(-1, 2), (1, 'Infinity'), (1, -1), ('0.001', 0), (1, '0.333')]:
        save_actuals(client, tested, 1, effort, cost, expected=422)
    save_actuals(client, tested, 2, 3, 100, expected=404)
    save_actuals(client, tested, 99, 3, 100, expected=404)
    row = save_actuals(client, tested, 1, None, 1)
    assert row['cost'] == dict(planned=0, actual=1, delta=1, delta_pct=None)
    assert row['effort']['actual'] is None


def test_mechanics_rank_by_tested_fraction_then_sample_size(client, today):
    for name, values in [('Puzzle', []), ('Idle', [20]), ('Sort', [91]), ('Merge', [80, 90])]:
        set_segments('a', [name], [])
        idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
        if not values:
            change(client, idea, PLAN)
        for value in values:
            idea = change(client, idea, dict(PLAN, planned_cost='42.50'))
            idea = change(client, idea, dict(TEST, value=value))
    report = client.get(f'{URL}/performance').json()
    assert [(r['mechanic'], r['rate']) for r in report['items']] == [
        ('Merge', 100), ('Sort', 100), ('Idle', 0), ('Puzzle', None)]
    assert report['total']['rate'] == 75 and report['total']['tested'] == 4
    assert report['total']['rounds'] == 5 and report['total']['cost']['paired'] == 0


def team_radar(client, today, plan, **filters):
    params = dict(target_date=today.isoformat(), include_opportunities=True, **filters)
    result = client.post('/api/signals/research-picks', params=params, json=plan)
    assert result.status_code == 200, result.text
    return result.json()


def test_team_radar_counts_rounds_and_requires_three_measurements_per_factor(client, today):
    plan = dict(capacity=4, use_team_history=True, cost_limit=0)

    def card(**changes):
        return team_radar(client, today, {**plan, **changes}, country='vn')['opportunities']['items'][0]

    base = card(use_team_history=False)
    assert 'team' not in base and card()['priority_score'] == base['score']
    idea = client.post(URL, json=radar_idea(client, today, country='us')).json()['idea']
    passed = dict(TEST, variant='B', value=90)
    for event in [PLAN, TEST, passed, GO, PLAN, passed, STOP, PLAN]:
        idea = change(client, idea, event)
    for version in [1, 5, 8]:
        save_actuals(client, idea, version, 4, 0)
    thin = card()
    assert thin['team']['kpi'] == dict(hits=2, count=2, points=0)
    assert thin['team']['effort']['count'] == thin['team']['cost']['count'] == 2
    assert thin['priority_score'] == base['score']
    idea = change(client, idea, passed)
    measured = card()
    team = measured['team']
    assert team['ideas'] == 1 and team['kpi'] == dict(hits=3, count=3, points=4)
    assert team['effort'] == dict(limit=4, hits=3, count=3, points=1)
    assert team['cost'] == dict(limit=0, hits=3, count=3, points=1)
    assert measured['priority_score'] == base['score'] + 6
    assert measured['decision'] == 'Cần xác minh nhãn'
    assert card(capacity=3)['team']['effort']['points'] == -1
    assert card(cost_limit=None)['team']['points'] == 5
    assert card(cost_limit=None)['team']['cost'] is None
    # Corrections are replacements, missing totals do not count as zero.
    save_actuals(client, idea, 1, None, '0.01', revision=1)
    updated = card()['team']
    assert updated['effort'] == dict(limit=4, hits=2, count=2, points=0)
    assert updated['cost'] == dict(limit=0, hits=2, count=3, points=0)
    assert card(cost_limit='0.01')['team']['cost']['points'] == 1
    assert card(use_team_history=False) == base


def test_team_radar_reorders_entire_shortlist_and_does_not_touch_game_scores(client, insert, today):
    names = ['Idle', 'Puzzle', 'Runner', 'Shooter', 'Sort']
    insert([make_record(name, i + age * 12, today - timedelta(days=age), title=name)
            for i, name in enumerate(names, 3) for age in (0, 1)])
    filters = dict(country='us', limit=1, offset=2)
    base = team_radar(client, today, {}, **filters)
    assert base['opportunities']['eligible'] == 6
    assert 'Sort' not in [c['mechanic'] for c in base['opportunities']['items']]
    selected = team_radar(client, today, {}, mechanic='Sort')['opportunities']['items'][0]
    idea = client.post(URL, json=dict(mechanic='Sort', single_mechanic=True, target_date=today.isoformat(),
                                      displayed=selected)).json()['idea']
    for _ in range(5):
        idea = change(client, idea, PLAN)
        save_actuals(client, idea, idea['version'], '4.99', '5.50')
        idea = change(client, idea, dict(TEST, value=80))
    plan = dict(use_team_history=True, cost_limit='5.50')
    personalized = team_radar(client, today, plan, **filters)
    best, *others = personalized['opportunities']['items']
    assert best['mechanic'] == 'Sort' and best['team']['base_rank'] == 6 and best['team']['rank'] == 1
    assert best['priority_score'] == best['score'] + 10 and best['score'] == sum(best['score_breakdown'].values())
    assert all(c['team']['points'] == 0 and c['team']['kpi']['count'] == 0 for c in others)
    assert personalized['games'] == base['games']
    assert team_radar(client, today, {}, **filters) == base
    assert team_radar(client, today, plan, country='us')['opportunities'] == personalized['opportunities']


def test_team_idea_recomputes_stale_ranking_and_freezes_original_budget(client, today):
    idea = client.post(URL, json=radar_idea(client, today, country='us')).json()['idea']
    plan = dict(use_team_history=True, cost_limit='8.01', estimates={'unrelated': 8})

    def source():
        card, = team_radar(client, today, plan)['opportunities']['items']
        return dict(target_date=today.isoformat(), mechanic='Merge', plan=plan, displayed=card)

    stale = source()
    for _ in range(3):
        idea = change(client, idea, PLAN)
        save_actuals(client, idea, idea['version'], 6, '8.02')
        idea = change(client, idea, TEST)
    assert client.post(URL, json=stale).status_code == 409
    current = source()
    assert client.post(URL, json=dict(current, plan=dict(plan, cost_limit=10))).status_code == 409
    saved = client.post(URL, json=current).json()['idea']
    snapshot = saved['snapshot']
    assert snapshot['team'] == current['displayed']['team'] and snapshot['team']['cost']['limit'] == 8.01
    assert snapshot['priority_score'] == snapshot['score'] - 6 and 'unrelated' not in str(snapshot)
    save_actuals(client, idea, 1, 1, 1, revision=1)
    assert source()['displayed']['team'] != snapshot['team']
    assert client.get(f"{URL}/{saved['id']}").json()['snapshot'] == snapshot


def test_team_history_preserves_recommendation_safeguards(client, insert, today):
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    for _ in range(5):
        idea = change(client, idea, PLAN)
        save_actuals(client, idea, idea['version'], 3, 50)
        idea = change(client, idea, dict(TEST, value=99))
    set_segments('a', ['Merge'], [])

    def card(estimate=4, **changes):
        plan = dict(use_team_history=True, mechanic_estimates={'Merge': estimate} if estimate else {}, **changes)
        return team_radar(client, today, plan, country='us', curated_only=True)['opportunities']['items'][0]

    assert card()['decision'] == 'Cần thêm dữ liệu'
    insert([make_record(game_id, i + age * 5, today - timedelta(days=age))
            for i, game_id in enumerate(['a', 'b', 'c'], 2) for age in range(8) if game_id != 'a' or age > 1])
    for game_id in ['b', 'c']:
        set_segments(game_id, ['Merge'], [])
    assert card(None)['decision'] == 'Cần ước tính'
    assert card(10)['decision'] == 'Cần giảm phạm vi'
    assert card(cost_limit=50)['decision'] == 'Đáng thử prototype'
    assert card(cost_limit='49.99')['decision'] == 'Cần rà soát ngân sách'
    assert card(2, capacity=2)['decision'] == 'Cần rà soát ngân sách'


def test_team_budget_validation_and_missing_chart_day(client, today, insert):
    for budget in [-1, 'NaN', '0.001', 1000000000]:
        response = client.post('/api/signals/research-picks', params=dict(target_date=today.isoformat()),
                               json=dict(use_team_history=True, cost_limit=budget))
        assert response.status_code == 422
    insert([make_record('new', 1, today, country='jp')])
    radar = team_radar(client, today, dict(use_team_history=True), country='jp')['opportunities']
    assert not radar['items'] and radar['missing_previous'] == (today - timedelta(days=1)).isoformat()
    assert 'missing_previous' not in team_radar(client, today, {})['opportunities']


def test_weekly_prototypes_apply_current_team_history_once_per_signal_and_keep_manual_actions(client, today, insert):
    insert([make_record('a', 26, today - timedelta(days=2), title='Merge')])
    idea = client.post(URL, json=radar_idea(client, today, country='us')).json()['idea']
    for _ in range(3):
        idea = change(client, idea, PLAN)
        save_actuals(client, idea, idea['version'], 5, 0)
        idea = change(client, idea, TEST)
        idea = change(client, idea, dict(TEST, value=90, variant='B'))
    params = dict(target_date=today.isoformat())
    path = '/api/report/weekly-prototypes'
    base = client.post(path, params=params).json()
    team = client.post(path, params=params, json=dict(use_team_history=True, cost_limit=0)).json()
    item, = team['items']
    assert len(item['scores']) == 2 and item['points'] == base['items'][0]['points'] + 12
    assert all(s['base'] + 6 == s['points'] for s in item['scores'])
    assert '3/3 vòng đạt KPI' in team['markdown'] and '3/3 vòng trong giới hạn USD' in team['markdown']
    assert client.get(f"{URL}/{idea['id']}").json()['history'] == idea['history']


def test_gdd_draft_uses_frozen_evidence_and_does_not_create_trials(client, today):
    source = radar_idea(client, today, country='vn', signal='surge')
    idea = client.post(URL, json=source).json()['idea']
    url = f"{URL}/{idea['id']}"
    set_segments('a', ['Idle'], [])
    doc = client.get(url + '/gdd').json()
    assert doc['plan_version'] is None and doc['round_number'] is None
    assert doc['filename'].endswith('-draft.md') and 'Bản nháp' in doc['title']
    text = doc['markdown']
    assert 'VN · Tăng mạnh' in text and 'MergeBoard.cs' in text and 'Idle' not in text
    assert idea['snapshot']['experiment'] in text and idea['snapshot']['scope'] in text
    assert 'Chưa chốt ngưỡng' in text and '3 ngày công' in text and 'Chưa có kế hoạch chi phí' in text
    assert client.get(url + '/gdd').json() == doc
    assert client.get(url).json() == idea
    assert client.get(url + '/gdd?plan_version=1').status_code == 404
    assert client.get(URL + '/999/gdd').status_code == 404
    stopped = change(client, idea, STOP)
    assert STOP['reason'] in client.get(url + '/gdd').json()['markdown']
    change(client, stopped, PLAN)
    assert STOP['reason'] not in client.get(url + '/gdd').json()['markdown']


def test_gdd_uses_plan_versions_and_latest_costs_per_round(client, today):
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    url = f"{URL}/{idea['id']}/gdd"
    second = dict(PLAN, hypothesis='Skip animation', metric='Mistakes', direction='lte', target=0, effort=2)
    for e in [dict(PLAN, planned_cost='32.99'), TEST, dict(TEST, variant='B', value=80), GO, second,
              dict(TEST, variant='C', runs=12, value=0, notes='New notes'), STOP]:
        idea = change(client, idea, e)
    save_actuals(client, idea, 1, 2, 0)
    save_actuals(client, idea, 5, 0, '14.01')
    latest = client.get(url).json()
    assert latest == client.get(url + '?plan_version=5').json()
    assert latest['plan_version'] == 5 and latest['round_number'] == 2 and latest['revision'] == 1
    assert latest['filename'].endswith('-v5.md')
    text = latest['markdown']
    assert 'Mistakes ≤ 0' in text and 'C · 12 ván · 0 · Đạt' in text and STOP['reason'] in text
    assert 'Thực tế 0 ngày công' in text and 'Dự kiến chưa ghi · Thực tế 14.01 USD' in text
    assert not any(s in text for s in ['32.99', 'Completion', TEST['notes'], GO['reason'], 'ScriptableObject'])
    first = client.get(url + '?plan_version=1').json()
    text = first['markdown']
    assert first['round_number'] == 1 and first['plan_version'] == 1 and first['revision'] == 1
    assert 'Completion (%) ≥ 80' in text and 'A · 10 ván · 70 · Chưa đạt' in text and 'B · 10 ván · 80 · Đạt' in text
    assert '20 ván' in text and GO['reason'] in text and 'Dự kiến 32.99 USD · Thực tế 0 USD' in text
    assert not any(s in text for s in ['14.01', 'New notes', 'Mistakes', STOP['reason'], second['hypothesis']])
    save_actuals(client, idea, 1, None, '13.01', revision=1)
    edited = client.get(url + '?plan_version=1').json()
    assert edited['revision'] == 2 and 'Thực tế 13.01 USD' in edited['markdown']
    assert client.get(url).json() == latest
    for version in [2, 4, 99]:
        assert client.get(url, params={'plan_version': version}).status_code == 404
    assert client.get(url + '?plan_version=0').status_code == 422
    assert client.get(f"{URL}/{idea['id']}").json()['history'] == idea['history']


def test_gdd_escapes_journal_text_and_limits_over_budget_scope(client, today):
    plan = dict(capacity=5, use_team_history=True, cost_limit=0)
    card, = team_radar(client, today, plan)['opportunities']['items']
    idea = client.post(URL, json=dict(target_date=today.isoformat(), plan=plan, displayed=card, mechanic='Merge')).json()['idea']
    url = f"{URL}/{idea['id']}/gdd"
    assert 'chưa ước tính' in client.get(url).json()['markdown']
    hypothesis = '<b>Only text</b>\n## Test\n- [ ] extra'
    idea = change(client, idea, dict(PLAN, hypothesis=hypothesis, effort=6, planned_cost='0.01'))
    idea = change(client, idea, dict(TEST, variant='**B**', notes='![example](image)\n- [x] done'))
    doc = client.get(url).json()
    text = doc['markdown']
    assert doc['sections'][0]['lines'][0] == hypothesis
    assert all(s not in text for s in ['<b>', '\n## Test', '\n- [x]', '![example]', '**B**'])
    assert text.count('\n- [ ] ') == len(doc['tasks'])
    assert 'Vượt hạn mức 1 ngày công' in text and 'vượt trần' in text and 'Ưu tiên theo đội' in text
    assert 'một biến thể' in text and 'ScriptableObject' not in text
    assert 'Đội chưa ghi quyết định' in text
    assert client.get(f"{URL}/{idea['id']}").json() == idea


def test_all_designs_have_specific_controls_checks_and_measurements(client, today):
    from app.analytics.design_radar import DESIGNS
    from app.analytics.prototype_gdd import build_gdd
    from app.analytics.unity_blueprints import BLUEPRINTS

    assert BLUEPRINTS.keys() == DESIGNS.keys()
    idea = client.post(URL, json=radar_idea(client, today)).json()['idea']
    for name, (loop, _, _, experiment, metric) in DESIGNS.items():
        card = dict(idea['snapshot'], mechanic=name, loop=loop, experiment=experiment, metric=metric)
        doc = build_gdd(dict(idea, mechanic=name, snapshot=card))
        rules = BLUEPRINTS[name]
        assert all(value in doc['markdown'] for value in [rules.controls, rules.check, rules.measurement,
                                                        rules.variant_a, rules.variant_b, rules.component, metric])
        assert len(set(t['key'] for t in doc['tasks'])) == len(doc['tasks'])
        assert all(t['check'] and t['priority'] for t in doc['tasks'])
        if name == 'Puzzle':
            assert 'ba bố cục' in doc['markdown'] and 'một màn ngắn' not in doc['markdown']
            assert any(t['key'] == 'setup' for t in doc['tasks'])


def test_gdd_replacement_plan_and_longer_scope(client, today):
    plan = dict(capacity=8)
    card, = team_radar(client, today, plan)['opportunities']['items']
    idea = client.post(URL, json=dict(target_date=today.isoformat(), plan=plan, displayed=card, mechanic='Merge')).json()['idea']
    url = f"{URL}/{idea['id']}/gdd"
    first = change(client, idea, dict(PLAN, effort=7))
    change(client, first, dict(PLAN, effort=1, hypothesis='Replacement'))
    old = client.get(url + '?plan_version=1').json()
    assert 'Replacement' not in old['markdown'] and 'Ba màn' in old['markdown']
    assert any(t['priority'] == 'P1' and t['key'] == 'levels' for t in old['tasks'])
    short = client.get(url).json()
    assert 'Replacement' in short['markdown'] and 'một biến thể' in short['markdown']
    assert not any(t['key'] in ('levels', 'variants') for t in short['tasks'])

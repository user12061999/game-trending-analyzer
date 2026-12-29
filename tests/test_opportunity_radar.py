from datetime import timedelta

from fastapi.testclient import TestClient

from app.analytics.opportunity_radar import save_morning_report
from app.analytics.research_picks import research_picks
from app.analytics.segments import set_segments
from tests.conftest import make_record


def test_distinct_opportunities_before_pagination(insert, today):
    names = ['Merge', 'Merge', 'Idle', 'Puzzle', 'Runner', 'Shooter', 'Simulation']
    insert([make_record(str(i), i + 1 + 15*d, today-timedelta(days=d), title=name)
            for i, name in enumerate(names) for d in (0, 1)])
    result = research_picks(today, limit=1, include_opportunities=True)
    radar = result['opportunities']
    assert len(result['games']) == 1 and radar['eligible'] == 6
    assert len({c['mechanic'] for c in radar['items']}) == 5
    assert [x['mechanic'] for x in radar['items']] == ['Merge', 'Idle', 'Puzzle', 'Runner', 'Shooter']
    assert len(radar['items'][0]['references']) == 2
    assert 'Merge' in save_morning_report(today).read_text(encoding='utf-8-sig')
    assert not research_picks(today, 'vn', include_opportunities=True)['opportunities']['items']


def test_opportunity_scope_and_saved_labels(insert, today):
    insert([make_record('a', 5, today), make_record('a', 20, today-timedelta(days=1)),
            make_record('b', 10, today)])
    set_segments('a', ['Merge', 'Idle'], [])
    result = research_picks(today, mechanic='Merge', capacity=4, estimates={'mobile_appstore:a': 10},
                            include_opportunities=True)
    card, = result['opportunities']['items']
    assert card['mechanic'] == 'Merge' and card['count'] == 1
    assert 'một biến thể' in card['scope'] and card['references'][0]['effort'] == 10
    assert card['effort_source'] == 'lead' and card['decision'] == 'Cần giảm phạm vi'


def test_group_score_rewards_breadth_over_one_spike_and_uses_every_pick(insert, today):
    # One game with a larger jump than any of the four runners.
    insert([make_record(str(i), i + gain * age, today - timedelta(days=age),
                        title='Merge' if i == 1 else 'Runner')
            for i, gain in enumerate([25, 10, 10, 10, 12], 1) for age in (0, 1)])
    result = research_picks(today, limit=1, include_opportunities=True)
    assert result['games'][0]['mechanics'] == ['Merge']
    runners, spike = result['opportunities']['items']
    assert runners['mechanic'] == 'Runner' and runners['score'] > spike['score']
    assert runners['candidates'] == 4 and len(runners['references']) == 3
    assert (runners['observed_ranks'], runners['possible_ranks']) == (8, 28)
    assert runners['score_breakdown'] == {'momentum': 20, 'competition': 0, 'evidence': 6, 'prototype_fit': 12}
    assert runners['score'] == 38 and runners['decision'] == 'Cần xác minh nhãn'
    assert runners['effort_source'] == 'default' and runners['effort'] is None
    assert result['opportunities'] == research_picks(today, offset=3, include_opportunities=True)['opportunities']


def test_weekly_coverage_requires_the_exact_day_and_same_market(insert, today):
    def records(country, ages):
        return [make_record(str(i), i + 5 * age, today - timedelta(days=age), country=country)
                for i in range(1, 4) for age in ages]

    insert(records('us', range(7)) + records('vn', [7]))
    for i in range(1, 4):
        set_segments(str(i), ['Merge'], [])

    def card():
        return research_picks(today, 'us', include_opportunities=True, curated_only=True,
                              mechanic_estimates={'Merge': 5})['opportunities']['items'][0]

    partial = card()
    assert partial['week_compared'] == 0 and partial['score_breakdown']['evidence'] == 20
    assert partial['decision'] == 'Cần thêm dữ liệu'
    insert(records('us', [7]))
    complete = card()
    assert complete['week_rising'] == complete['week_compared'] == 3
    assert complete['score_breakdown']['evidence'] == 25
    assert complete['score'] == partial['score'] + 13
    assert complete['decision'] == 'Đáng thử prototype'


def test_density_cap_uses_active_label_coverage_and_known_studios(insert, today):
    insert([dict(make_record(str(i), i + 12 * age, today - timedelta(days=age),
                             title='Merge' if i <= 3 else 'Idle' if i <= 6 else 'Puzzle'),
                 developer=f'Studio {i}' if i <= 3 else 'Unknown')
            for i in range(1, 51) for age in ([0, 1] if i <= 6 else [0])])
    for i in range(1, 4):
        set_segments(str(i), ['Merge'], [])
    radar = research_picks(today, include_opportunities=True)['opportunities']
    assert radar['labeled'] == radar['total'] == 50
    merge, idle = radar['items']
    assert merge['share'] == idle['share'] == 6
    assert not merge['density_limited'] and merge['score_breakdown']['competition'] == 9
    assert idle['density_limited'] and idle['score_breakdown']['competition'] == 7
    assert merge['decision'] == 'Cần ước tính'
    strict = research_picks(today, include_opportunities=True, curated_only=True)['opportunities']
    assert strict['labeled'] == 3 and strict['total'] == 50
    reviewed, = strict['items']
    assert reviewed['share'] == 6 and reviewed['density_limited']
    assert reviewed['score_breakdown']['competition'] == 7


def test_group_plan_is_independent_of_game_estimates_and_reports(insert, today):
    from app.main import app
    client = TestClient(app)
    insert([make_record('g', 5 + 10 * age, today - timedelta(days=age)) for age in (0, 1)])
    set_segments('g', ['Idle', 'Merge'], [])
    url = '/api/signals/research-picks'
    params = {'target_date': today.isoformat(), 'include_opportunities': True}
    plan = {'capacity': 4, 'estimates': {'mobile_appstore:g': 4}, 'mechanic_estimates': {'Idle': 20}}
    result = client.post(url, params=params, json=plan).json()
    merge, idle = result['opportunities']['items']
    assert merge['mechanic'] == 'Merge' and merge['effort_source'] == 'lead'
    assert idle['mechanic'] == 'Idle' and idle['effort_source'] == 'mechanic'
    assert idle['decision'] == 'Cần giảm phạm vi' and 'một biến thể' in idle['scope']
    assert idle['score_breakdown']['prototype_fit'] == 5 and merge['score'] == idle['score'] + 20
    assert result['games'][0]['score_breakdown']['prototype_fit'] == 25
    assert client.post(url, params=params, json={'mechanic_estimates': {'Idle': 0}}).status_code == 422
    default = client.get(url, params=params).json()['opportunities']
    report = save_morning_report(today).read_text(encoding='utf-8-sig')
    for i, card in enumerate(default['items'], 1):
        assert card['score'] == sum(card['score_breakdown'].values())
        assert f"{i}. {card['mechanic']} · {card['score']}/100 · {card['decision']}" in report
        assert card['next_step'] in report and 'Khả thi 12/25' in report
    assert 'So với 7 ngày trước thiếu mốc' in report


def test_entries_do_not_count_as_measured_rises(insert, today):
    insert([make_record(str(i), i, today - timedelta(days=1)) for i in range(1, 51)] +
           [make_record('a', 1, today, title='Merge')])
    item, = research_picks(today, signal='entry', include_opportunities=True)['opportunities']['items']
    assert item['compared'] == item['rising'] == item['week_compared'] == 0
    assert item['observed_ranks'] == 1 and item['score_breakdown']['momentum'] == 1
    assert item['decision'] == 'Cần xác minh nhãn'

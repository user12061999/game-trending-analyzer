"""Weekly prototype ranking, traceability and offline export."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app.analytics.research_picks import research_picks
from app.analytics.segments import set_segments
from app.analytics.weekly_prototypes import save_weekly_prototypes, weekly_prototypes
from app.services.chart_sources import record_chart_run
from tests.conftest import make_record


URL = '/api/report/weekly-prototypes'


def test_week_scores_all_mechanics_before_daily_top_five_and_weekly_top_three(insert, today):
    # Sort is sixth on the first day, then the only mechanic with another signal.
    names = ['Idle', 'Merge', 'Puzzle', 'Runner', 'Shooter', 'Sort']
    insert([make_record(name, i + age * 12, today - timedelta(days=age), title=name)
            for i, name in enumerate(names, 1) for age in (1, 2)] + [make_record('Sort', 6, today, title='Sort')])
    day = today - timedelta(days=1)
    first = research_picks(day, include_opportunities=True)['opportunities']
    assert first['eligible'] == 6 and 'Sort' not in [c['mechanic'] for c in first['items']]
    data = weekly_prototypes(today)
    assert data['eligible'] == 6 and [i['mechanic'] for i in data['items']] == ['Sort', 'Idle', 'Merge']
    best = data['items'][0]
    assert [s['date'] for s in best['scores']] == [day.isoformat(), today.isoformat()]
    assert best['points'] == sum(s['points'] for s in best['scores'])
    assert best['last_signal'] == today.isoformat() and best['card']['references'][0]['rank'] == 6
    assert data['markdown'].count('## ') == 3 and 'Chưa ước tính ngày công' in data['markdown']
    for item in data['items']:
        for key in ['metric', 'scope', 'experiment', 'decision', 'next_step']:
            assert item['card'][key] in data['markdown']


def test_week_excludes_bad_charts_and_future_signals_without_bridging_missing_days(insert, today):
    insert([make_record('x', 1 + age * 5, today - timedelta(days=age), title='Runner')
            for age in [8, 7, 6, 5, 4, 3, 1]] + [make_record('x', 1, today + timedelta(days=1), title='Runner')])
    # A partial run overrides the stored rows on day 5 and invalidates the following daily movement.
    record_chart_run([], 'mobile_appstore', 'us', 'top_grossing', top_n=50, complete=False,
                     snapshot_date=(today - timedelta(days=5)).isoformat())
    report = weekly_prototypes(today)
    assert report['start'] == (today - timedelta(days=6)).isoformat() and report['end'] == today.isoformat()
    assert len(report['days']) == 7 and report['covered'] == 4 and report['comparable'] == 2
    assert report['days'][2]['missing_previous'] == (today - timedelta(days=5)).isoformat()
    best, = report['items']
    assert [d['date'] for d in best['scores']] == [(today - timedelta(days=n)).isoformat() for n in [6, 3]]
    assert best['last_signal'] == (today - timedelta(days=3)).isoformat()
    assert '4/7 ngày' in report['markdown'] and '2/7 ngày' in report['markdown']
    assert (today + timedelta(days=1)).isoformat() not in report['markdown']


def test_weekly_report_keeps_radar_filters_estimates_and_approved_evidence(insert, today):
    from app.main import app
    client = TestClient(app)
    insert([make_record(name, i + 8 * age, today - timedelta(days=age), country=market, title=name)
            for i, name in enumerate(('Runner', 'Merge'), 1) for market in ('vn', 'us') for age in (0, 1, 2)])
    set_segments('Runner', ['Runner'], [])
    params = dict(target_date=today.isoformat(), country='vn', curated_only=True, signal='multi')
    plan = dict(capacity=2, estimates={'mobile_appstore:Runner': 1, 'unrelated': 7}, mechanic_estimates={'Runner': 4})
    res = client.post(URL, params=params, json=plan)
    assert res.status_code == 200, res.text
    report = res.json()
    item, = report['items']
    assert item['mechanic'] == 'Runner' and item['card']['references'][0]['country'] == 'vn'
    assert len(item['scores']) == 2 and item['card']['decision'] == 'Cần giảm phạm vi'
    assert 'Vượt 2 ngày công' in report['markdown'] and 'Chỉ nhãn đã duyệt' in report['markdown']
    assert 'unrelated' not in res.text
    for filters in [dict(mechanic='Merge'), dict(country='jp'), dict(signal='entry')]:
        empty = client.post(URL, params={**params, **filters}, json=plan).json()
        assert empty['items'] == [] and 'Chưa có cơ chế đủ tín hiệu' in empty['markdown']
    for bad in [dict(signal='wrong'), dict(target_date='0001-01-13'), dict(target_date='2026-12-32')]:
        assert client.post(URL, params={**params, **bad}).status_code == 422
    for bad in [dict(capacity=0), dict(cost_limit=-1), dict(cost_limit='0.005')]:
        assert client.post(URL, params=params, json=bad).status_code == 422


def test_markdown_is_safe_and_default_file_updates_without_personal_settings(insert, today):
    path = save_weekly_prototypes(today)
    assert path.name == 'weekly-latest.md' and 'Chưa có cơ chế' in path.read_text(encoding='utf-8')
    title = 'Merge <b>test</b>\n## other ![cover](example)'
    insert([make_record('g', 3 + 10 * age, today - timedelta(days=age), title=title) for age in (0, 1)])
    custom = weekly_prototypes(today, use_team_history=True, capacity=7, cost_limit=0, mechanic_estimates={'Merge': 3})
    assert '0.00 USD' in custom['markdown'] and 'Chưa đo KPI' in custom['markdown']
    assert '3/7 ngày công' in custom['markdown']
    assert save_weekly_prototypes(today) == path
    content = path.read_text(encoding='utf-8')
    assert content == weekly_prototypes(today)['markdown']
    assert '5 ngày công' in content and 'Chưa ước tính' in content and 'Sổ của đội' not in content
    assert '<b>' not in content and '\n## other' not in content and '![cover]' not in content
    assert not path.with_suffix('.tmp').exists()

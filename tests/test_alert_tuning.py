"""Threshold tuning replays observed complete charts without sending or writing."""

from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.analytics.alert_tuning import preview_alert_tuning
from app.database.db import get_db_connection
from app.services.chart_sources import record_chart_run
from tests.conftest import make_record


def _chart(insert, day, rank, country='us', platform='mobile_appstore', source='official_chart', top_n=50, complete=True):
    kind = 'external_top_free' if source == 'external_chart' else 'top_grossing'
    rows = [dict(make_record('target' if position == rank else f'filler-{position}', position, day,
                            platform=platform, country=country, ranking_type=kind),
                 rank_source=source, source_url='https://source.example/chart')
            for position in range(1, top_n + 1)]
    insert(rows)
    if complete is not None:
        record_chart_run(rows, platform, country, kind, top_n, snapshot_date=day.isoformat(), complete=complete)
    return rows


def _config(**changes):
    return {'breakout_threshold': 15, 'breakout_cooldown_days': 3,
            'sustained_min_gain': 10, 'sustained_window_days': 7,
            'enable_breakout_alerts': True, 'enable_sustained_alerts': False, **changes}


def test_replay_uses_calendar_pairs_and_cooldown_per_chart(insert, today):
    start = today - timedelta(days=7)
    for offset, rank in enumerate([40, 20, 39, 19, 38, 18, 37, 17]):
        for country in ('us', 'vn'):
            _chart(insert, start + timedelta(days=offset), rank, country=country)
    result = preview_alert_tuning(_config(), days=7, target_per_day=1, end_date=today)
    assert result['coverage']['days_with_pairs'] == 7
    assert result['coverage']['pair_coverage_pct'] == 100
    assert result['current']['items'] == 4  # Target rises on four days, but cooldown allows two per chart.
    assert result['current']['messages'] == 4
    assert [row['items'] for row in result['current']['daily']] == [2, 0, 0, 0, 2, 0, 0]
    assert {row['country'] for row in result['current']['by_chart']} == {'us', 'vn'}
    assert result['sufficient_data'] and result['recommendation']


def test_partial_missing_and_search_charts_are_not_evidence_of_zero_movement(insert, today):
    start = today - timedelta(days=7)
    for offset, rank in enumerate([45, 25, 40, 20, 35, 15, 30, 10]):
        if offset == 3:
            continue
        _chart(insert, start + timedelta(days=offset), rank, complete=False if offset == 6 else True)
    # A large search jump has no bearing on rank alerts.
    insert([dict(make_record('search', 50, today - timedelta(days=1), platform='mobile_googleplay', ranking_type='search_free'), rank_source='search_results'),
            dict(make_record('search', 1, today, platform='mobile_googleplay', ranking_type='search_free'), rank_source='search_results')])
    result = preview_alert_tuning(_config(breakout_cooldown_days=0), 7, 3, today)
    rows = result['current']['daily']
    assert rows[2]['comparable_charts'] == rows[3]['comparable_charts'] == 0
    assert rows[-2]['comparable_charts'] == rows[-1]['comparable_charts'] == 0
    assert not result['sufficient_data'] and result['recommendation'] is None
    assert result['coverage']['charts'] == 1
    assert result['coverage']['excluded_chart_days_including_warmup']['failed_or_partial'] == 1


def test_unrecorded_legacy_completeness_is_disclosed_and_not_used(insert, today):
    for offset in range(8):
        _chart(insert, today - timedelta(days=7 - offset), 50 - offset * 5, complete=None)
    result = preview_alert_tuning(_config(), 7, 3, today)
    assert not result['sufficient_data']
    assert result['current']['items'] == 0
    assert result['current']['items_per_covered_day'] is None
    assert result['coverage']['excluded_chart_days_including_warmup']['unrecorded_completeness'] == 8


def test_latest_failed_run_overrides_old_complete_snapshots(insert, today):
    _chart(insert, today - timedelta(days=1), 40)
    rows = _chart(insert, today, 1)
    record_chart_run(rows, 'mobile_appstore', 'us', 'top_grossing', 50, status='failed',
                     snapshot_date=today.isoformat(), source_name='new-attempt')
    result = preview_alert_tuning(_config(), 7, 3, today)
    assert result['current']['daily'][-1]['items'] == 0
    assert result['current']['daily'][-1]['comparable_charts'] == 0


def test_external_charts_are_allowed_and_provider_mismatch_is_not_used(insert, today):
    _chart(insert, today - timedelta(days=1), 40, platform='mobile_googleplay', source='external_chart')
    rows = _chart(insert, today, 1, platform='mobile_googleplay', source='external_chart')
    valid = preview_alert_tuning(_config(), 7, 3, today)
    assert valid['current']['items'] == 1
    record_chart_run(rows, 'mobile_googleplay', 'us', 'external_top_free', 50,
                     source_name='provider-change', source_url='https://other.example/chart', snapshot_date=today.isoformat())
    invalid = preview_alert_tuning(_config(), 7, 3, today)
    assert invalid['current']['items'] == 0
    assert invalid['coverage']['excluded_chart_days_including_warmup']['inconsistent_chart'] == 1


def test_sustained_replay_requires_complete_window_and_rejects_single_spikes(insert, today):
    for offset in range(15):
        _chart(insert, today - timedelta(days=14 - offset), 45 - offset * 2)
    settings = _config(enable_breakout_alerts=False, enable_sustained_alerts=True,
                       sustained_window_days=3, sustained_min_gain=3)
    result = preview_alert_tuning(settings, 7, 1, today)
    assert result['sufficient_data']
    assert result['current']['items'] >= 2
    assert result['current']['messages'] == result['current']['items']
    assert all(row['sustained_items'] <= 1 for row in result['current']['daily'])
    assert all(row['complete_sustained_windows'] == 1 for row in result['current']['daily'])
    # A single jump in an otherwise flat window does not qualify.
    _chart(insert, today, 1, country='vn')
    _chart(insert, today - timedelta(days=1), 40, country='vn')
    _chart(insert, today - timedelta(days=2), 40, country='vn')
    with_spike = preview_alert_tuning(settings, 7, 1, today)
    assert not any(row['country'] == 'vn' for row in with_spike['current']['by_chart'])


def test_breakout_replay_limits_five_items_per_daily_delivery(insert, today):
    for offset in (0, 1):
        rows = [dict(make_record(f'game-{position}' if offset == 0 else f'game-{51-position}', position,
                                today - timedelta(days=1 - offset)),
                     rank_source='official_chart', source_url='https://source.example/chart')
                for position in range(1, 51)]
        insert(rows)
        record_chart_run(rows, 'mobile_appstore', 'us', 'top_grossing', 50)
    result = preview_alert_tuning(_config(breakout_threshold=1), 7, 3, today)
    assert result['current']['daily'][-1]['breakout_candidates'] == 25
    assert result['current']['daily'][-1]['breakout_items'] == 5


def test_endpoint_is_read_only_and_never_returns_channel_configuration(temp_db, monkeypatch):
    from app.routers import alert_tuning
    monkeypatch.setattr(alert_tuning.notifier, 'get_config', lambda: _config(telegram_bot_token='do-not-expose', discord_webhook_url='do-not-expose'))
    monkeypatch.setattr(alert_tuning.notifier, 'save_config', lambda *a, **k: pytest.fail('Preview must not write settings'))
    monkeypatch.setattr(alert_tuning.notifier, 'send_test_alert', lambda: pytest.fail('Preview must not send messages'))
    app = FastAPI()
    app.include_router(alert_tuning.router)
    response = TestClient(app).get('/api/alerts/tuning?days=7&target_per_day=3')
    assert response.status_code == 200
    assert response.json()['recommendation'] is None
    assert 'do-not-expose' not in response.text
    conn = get_db_connection()
    try:
        assert conn.execute('SELECT COUNT(*) FROM alert_log').fetchone()[0] == 0
    finally:
        conn.close()
    assert TestClient(app).get('/api/alerts/tuning?days=999').status_code == 422
    assert TestClient(app).get('/api/alerts/tuning?target_per_day=0').status_code == 422


def test_preview_rejects_future_date_and_invalid_target(temp_db, today):
    with pytest.raises(ValueError):
        preview_alert_tuning({}, end_date=today + timedelta(days=1))
    with pytest.raises(ValueError):
        preview_alert_tuning({}, target_per_day=True)
    with pytest.raises(ValueError):
        preview_alert_tuning(_config(sustained_window_days=30, breakout_cooldown_days=30), days=30, end_date=date(1, 3, 1))


def test_failed_sources_without_snapshots_count_against_coverage(insert, today):
    for offset in range(8):
        _chart(insert, today - timedelta(days=7 - offset), 45 - offset * 4)
    record_chart_run([], 'mobile_googleplay', 'vn', 'external_top_free', 50, status='failed',
                     snapshot_date=today.isoformat(), source_name='unavailable-provider')
    result = preview_alert_tuning(_config(), 7, 3, today)
    assert result['coverage']['charts'] == 2
    assert result['coverage']['pair_coverage_pct'] == 50
    assert result['coverage']['excluded_chart_days_including_warmup']['failed_or_partial'] == 1
    assert not result['sufficient_data'] and result['recommendation'] is None
    missing = next(row for row in result['coverage']['by_chart'] if row['country'] == 'vn')
    assert missing['days_with_pairs'] == 0


def test_good_aggregate_coverage_does_not_hide_unusable_chart(insert, today):
    for country in ('us', 'vn', 'jp', 'kr'):
        for offset in range(8):
            _chart(insert, today - timedelta(days=7 - offset), 45 - offset * 4, country=country)
    record_chart_run([], 'mobile_googleplay', 'us', 'external_top_free', 50, status='failed',
                     snapshot_date=today.isoformat(), source_name='unavailable-provider')
    result = preview_alert_tuning(_config(), 7, 3, today)
    assert result['coverage']['pair_coverage_pct'] == 80
    assert result['recommendation'] is None


def test_provider_changes_break_comparison_until_enough_new_history(insert, today):
    _chart(insert, today - timedelta(days=1), 40)
    rows = _chart(insert, today, 1)
    record_chart_run(rows, 'mobile_appstore', 'us', 'top_grossing', 50,
                     source_name='different-provider', snapshot_date=today.isoformat())
    result = preview_alert_tuning(_config(), 7, 3, today)
    assert result['current']['items'] == 0
    assert result['current']['daily'][-1]['comparable_charts'] == 0


def test_dated_provider_url_can_change_without_changing_provider(insert, today):
    for age, rank in ((1, 40), (0, 1)):
        day = today - timedelta(days=age)
        rows = _chart(insert, day, rank)
        conn = get_db_connection()
        try:
            url = f'https://source.example/chart?date={day.isoformat()}'
            conn.execute('UPDATE snapshots SET source_url=? WHERE snapshot_date=?', (url, day.isoformat()))
            conn.execute('UPDATE chart_runs SET source_url=? WHERE snapshot_date=?', (url, day.isoformat()))
            conn.commit()
        finally:
            conn.close()
    result = preview_alert_tuning(_config(), 7, 3, today)
    assert result['current']['items'] == 1


def test_search_collection_runs_do_not_affect_chart_coverage(temp_db, today):
    record_chart_run([], 'mobile_googleplay', 'us', 'search_free', 50, status='failed',
                     snapshot_date=today.isoformat(), source_name='search')
    result = preview_alert_tuning(_config(), 7, 3, today)
    assert result['coverage']['charts'] == 0


def test_alert_tuning_is_registered_in_application_and_dashboard(temp_db):
    from app.main import app
    client = TestClient(app)
    response = client.get('/api/alerts/tuning?days=14&target_per_day=3')
    assert response.status_code == 200
    assert response.json()['days'] == 14
    assert client.get('/api/alerts/tuning?days=8').status_code == 422
    page = client.get('/')
    assert page.status_code == 200
    assert 'id="alertTuningForm"' in page.text
    assert '/static/js/alert-tuning.js' in page.text

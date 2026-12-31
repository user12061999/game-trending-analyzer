"""Audit unknown legacy days separately from failed or absent collection."""

from datetime import datetime, timedelta
import json
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.database.db import get_db_connection, log_crawl
from app.data_quality import infer_rank_source
from app.services.chart_sources import record_chart_run
from app.services import crawl_coverage as coverage
from tests.conftest import make_record


def _spec(platform='mobile_appstore', kind='top_grossing', top_n=3, **kwargs):
    source = dict(platform=platform, country='us', ranking_type=kind, top_n=top_n, source_name='crawler', **kwargs)
    source['key'] = ':'.join(source[key] for key in ('platform', 'country', 'ranking_type'))
    return source


def _rows(source, day, n):
    return [dict(make_record(f'game-{rank}', rank, day, platform=source['platform'],
                             country=source['country'], ranking_type=source['ranking_type']),
                 rank_source=('external_chart' if source['ranking_type'].startswith('external_') else
                              infer_rank_source(source['platform'], source['ranking_type'])),
                 source_url='https://provider.example/chart') for rank in range(1, n + 1)]


def _record(source, rows, day, **kwargs):
    record_chart_run(rows, source['platform'], source['country'], source['ranking_type'], source['top_n'],
                     snapshot_date=day.isoformat(), source_name=source['source_name'], **kwargs)


def test_history_distinguishes_missing_unverified_failed_partial_and_complete(insert, today, monkeypatch):
    ranked, sample = _spec(), _spec('mobile_googleplay', 'search_free')
    monkeypatch.setattr(coverage, 'expected_sources', lambda countries=None: [ranked, sample])
    start = today - timedelta(days=4)
    for offset, size in [(1, 2), (2, 3), (3, 2), (4, 3)]:
        day = start + timedelta(days=offset)
        rows = _rows(ranked, day, size)
        insert(rows)
        if offset > 1:
            _record(ranked, [] if offset == 2 else rows, day, status='failed' if offset == 2 else 'success')
    sample_rows = _rows(sample, today - timedelta(days=1), 1)
    insert(sample_rows)
    _record(sample, sample_rows, today - timedelta(days=1))
    result = coverage.coverage_history(5, today)
    assert result['ranked_chart_days'] == dict(complete=1, unverified=1, failed=1, partial=1, missing=1, configuration_changed=0)
    assert result['days_with_any_snapshot'] == 4 and result['days_without_any_snapshot'] == 1
    assert result['days_with_unverified_charts'] == 1
    assert result['daily'][-2]['samples_collected'] == 1
    assert result['daily'][-2]['partial_charts'] == 1
    assert result['daily'][-1]['is_current_day']
    assert result['sources'][0]['days_with_snapshots'] == 4
    assert result['expected_charts'] == result['expected_samples'] == 1


def test_manifest_without_daily_snapshots_is_not_complete(insert, today, monkeypatch):
    source = _spec()
    monkeypatch.setattr(coverage, 'expected_sources', lambda countries=None: [source])
    rows = _rows(source, today, 3)
    insert([{**row, 'period_type': 'weekly'} for row in rows])
    _record(source, rows, today)
    result = coverage.daily_coverage()
    assert not result['all_complete']
    assert result['sources'][0]['reason'] == 'snapshot_mismatch'
    assert result['sources'][0]['observed_items_count'] == 0
    assert coverage.coverage_history(1)['daily'][0]['records'] == 0


def test_duplicate_ranks_and_inconsistent_provenance_are_not_complete(insert, today, monkeypatch):
    source = _spec()
    monkeypatch.setattr(coverage, 'expected_sources', lambda countries=None: [source])
    rows = _rows(source, today, 3)
    _record(source, rows, today)
    insert([{**row, 'rank': 1} for row in rows])
    assert coverage.daily_coverage()['sources'][0]['reason'] == 'snapshot_mismatch'
    insert([{**row, 'rank_source': 'search_results'} for row in rows])
    assert coverage.daily_coverage()['sources'][0]['reason'] == 'provenance_mismatch'


def test_search_samples_can_have_multiple_query_urls_without_claiming_chart_completeness(insert, today, monkeypatch):
    from app.crawlers.orchestrator import CrawlerOrchestrator
    source = _spec('mobile_googleplay', 'search_free', top_n=30)
    monkeypatch.setattr(coverage, 'expected_sources', lambda countries=None: [source])
    rows = _rows(source, today, 2)
    rows[1]['source_url'] = 'https://provider.example/another-query'
    assert CrawlerOrchestrator()._save_batch(rows, source['platform'], source['country'],
                                            source['ranking_type'], source['top_n']) == 2
    result = coverage.daily_coverage()['sources'][0]
    assert result['status'] == 'complete' and result['reason'] == 'sample_collected'
    history = coverage.coverage_history(1)
    assert history['expected_charts'] == 0 and history['daily'][0]['complete_charts'] == 0
    assert history['daily'][0]['samples_collected'] == 1


def test_config_change_is_not_a_missing_crawl_or_failure(insert, today, monkeypatch):
    source = _spec('mobile_googleplay', 'external_top_free', config_hash='new-config')
    source['source_name'] = 'android_feed'
    monkeypatch.setattr(coverage, 'expected_sources', lambda countries=None: [source])
    rows = _rows(source, today, 3)
    insert(rows)
    _record(source, rows, today, config_hash='old-config')
    result = coverage.daily_coverage()['sources'][0]
    assert result['status'] == 'missing' and result['reason'] == 'configuration_changed'
    history = coverage.coverage_history(1)
    assert history['ranked_chart_days']['configuration_changed'] == 1
    assert history['ranked_chart_days']['failed'] == history['ranked_chart_days']['missing'] == 0


def test_legacy_failure_without_manifest_is_still_a_failed_attempt(temp_db, today, monkeypatch):
    source = _spec()
    monkeypatch.setattr(coverage, 'expected_sources', lambda countries=None: [source])
    log_crawl(source['platform'], source['country'], source['ranking_type'], 0, 'failed', 'network unavailable')
    result = coverage.daily_coverage()['sources'][0]
    assert result['status'] == 'failed' and result['reason'] == 'legacy_failure'
    assert result['last_attempt'] and result['error'] == 'network unavailable'


def test_read_only_history_does_not_create_completeness_for_legacy_rows(insert, temp_db, today, monkeypatch):
    source = _spec()
    monkeypatch.setattr(coverage, 'expected_sources', lambda countries=None: [source])
    insert(_rows(source, today, 3))
    with sqlite3.connect(temp_db.as_uri() + '?mode=ro', uri=True) as conn:
        conn.row_factory = sqlite3.Row
        result = coverage.coverage_history(1, connection=conn)
        assert result['ranked_chart_days']['unverified'] == 1
        assert conn.execute('SELECT COUNT(*) FROM chart_runs').fetchone()[0] == 0
        assert conn.total_changes == 0
    assert coverage.daily_coverage()['sources'][0]['reason'] == 'unverified_completeness'


def test_audit_api_validates_window_and_keeps_current_day_explicit(temp_db):
    from app.routers import crawl
    app = FastAPI()
    app.include_router(crawl.router)
    client = TestClient(app)
    assert client.get('/api/crawl/coverage?days=0').status_code == 422
    tomorrow = (datetime.now().date() + timedelta(days=1)).isoformat()
    assert client.get('/api/crawl/coverage', params={'end_date': tomorrow}).status_code == 422
    response = client.get('/api/crawl/coverage?days=7')
    assert response.status_code == 200
    assert len(response.json()['daily']) == 7 and response.json()['daily'][-1]['is_current_day']


def test_audit_cli_is_read_only(temp_db, capsys):
    from scripts.audit_crawl_coverage import main
    assert main(['--days', '7']) == 0
    output = json.loads(capsys.readouterr().out)
    assert output['days_without_any_snapshot'] == 7
    with get_db_connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM chart_runs').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0] == 0

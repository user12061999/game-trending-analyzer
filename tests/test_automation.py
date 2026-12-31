import sqlite3
import pytest

from app import config
from app.services import crawl_lock
from app.services.crawl_service import CrawlService
from tests.conftest import make_record, days_ago


class FakeOrchestrator:
    def __init__(self):
        self.calls = 0

    def run_full_crawl(self, countries=None, sources=None):
        self.calls += 1
        self.sources = sources
        from app.services.chart_sources import record_chart_run
        from app.database.db import get_db_connection, save_snapshot_batch
        from datetime import date
        total = 0
        for source in sources or []:
            rank_source = ('search_results' if source['ranking_type'].startswith('search_') else
                           'activity_sample' if source['ranking_type'] == 'activity' else 'official_chart')
            url = f"https://source.example/{source['key']}"
            rows = [dict(make_record(f"{source['key']}-{rank}", rank, date.today(),
                                     platform=source['platform'], country=source['country'],
                                     ranking_type=source['ranking_type']), rank_source=rank_source,
                         source_url=url, source_country=source['country'])
                    for rank in range(1, source['top_n'] + 1)]
            conn = get_db_connection()
            try:
                conn.execute('DELETE FROM snapshots WHERE platform=? AND country=? AND ranking_type=? '
                             "AND snapshot_date=? AND period_type='daily'",
                             (source['platform'], source['country'], source['ranking_type'], date.today().isoformat()))
                save_snapshot_batch(rows, connection=conn)
                record_chart_run(rows, source['platform'], source['country'], source['ranking_type'],
                                 source['top_n'], source_name=source['source_name'], connection=conn,
                                 config_hash=source.get('config_hash'))
                conn.commit()
            finally:
                conn.close()
            total += len(rows)
        return {"total_items": total}


class FakeAnalyzer:
    def get_market_overview(self):
        return {"rising_games": []}


def _service(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    orch = FakeOrchestrator()
    return CrawlService(orch, FakeAnalyzer(), notifier=None), orch


def test_lock_blocks_second_process(temp_db, tmp_path, monkeypatch):
    service, orch = _service(tmp_path, monkeypatch)
    assert crawl_lock.acquire("other-process")
    assert service.is_crawling is True
    assert service.run_crawl(reason="test") is None
    assert orch.calls == 0
    crawl_lock.release()
    assert service.run_crawl(reason="test")["total_items"] > 0
    assert not crawl_lock.lock_path().exists()  # released after the run


def test_stale_lock_is_ignored(temp_db, tmp_path, monkeypatch):
    import os, time
    service, orch = _service(tmp_path, monkeypatch)
    crawl_lock.lock_path().write_text("{}", encoding="utf-8")
    old = time.time() - crawl_lock.STALE_AFTER_SECONDS - 60
    os.utime(crawl_lock.lock_path(), (old, old))
    assert service.run_crawl(reason="test") is not None
    assert orch.calls == 1


def test_skip_if_already_crawled_today(temp_db, tmp_path, monkeypatch):
    service, orch = _service(tmp_path, monkeypatch)
    assert service.run_crawl(reason="auto", skip_if_done_today=True) is not None  # no data yet -> crawls
    assert service.run_crawl(reason="auto", skip_if_done_today=True) is None
    assert service.last_run["skipped"]
    assert orch.calls == 1
    assert service.run_crawl(reason="manual") is not None  # manual crawl still allowed
    assert orch.calls == 2


def test_retry_repairs_only_chart_with_mismatched_stored_snapshots(temp_db, insert, tmp_path, monkeypatch):
    from app.services.crawl_coverage import daily_coverage
    service, orch = _service(tmp_path, monkeypatch)
    assert service.run_crawl(reason='auto', skip_if_done_today=True) is not None
    assert daily_coverage()['all_complete']
    insert([make_record('unexpected-extra-game', 1, days_ago(0))])
    assert not daily_coverage()['all_complete']
    assert service.run_crawl(reason='source-retry', retry_missing=True) is not None
    assert len(orch.sources) == 1
    assert orch.sources[0]['key'] == 'mobile_appstore:us:top_grossing'
    assert daily_coverage()['all_complete']


def test_crawl_once_script_exit_codes(temp_db, insert, tmp_path, monkeypatch):
    import scripts.crawl_once as co
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    import app.crawlers.orchestrator as orch_mod
    monkeypatch.setattr(orch_mod.CrawlerOrchestrator, "run_full_crawl", lambda self, countries=None, sources=None: {"total_items": 3})
    assert co.main([]) == 1  # An item count without complete stored charts is not a successful day.
    insert([make_record("g", 1, days_ago(0))])
    assert co.main([]) == 1  # still repairs missing sources; a lone snapshot no longer skips the day
    assert crawl_lock.acquire("someone-else")
    assert co.main(["--force"]) == 2
    crawl_lock.release()
    assert (tmp_path / "logs").exists()


@pytest.mark.parametrize('status,complete,items,expected', [
    ('success', True, 5, 0), ('partial', False, 5, 1), ('failed', True, 5, 1),
    ('success', False, 5, 1), (None, None, 0, 1),
])
def test_crawl_once_reports_failures_even_when_some_items_are_returned(
        temp_db, tmp_path, monkeypatch, status, complete, items, expected):
    from scripts import crawl_once
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    result = {'total_items': items}
    if status is not None:
        result['status'] = status
    if complete is not None:
        result['coverage'] = {'all_complete': complete}
    monkeypatch.setattr(CrawlService, 'run_crawl', lambda *args, **kwargs: result)
    assert crawl_once.main(['--no-notifications']) == expected


def test_crawl_once_can_disable_notifications_without_changing_saved_config(temp_db, tmp_path, monkeypatch):
    from scripts import crawl_once
    from app.notifications import notifier
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(notifier, 'AlertNotifier', lambda: pytest.fail('Notifications must stay disabled'))
    monkeypatch.setattr(CrawlService, 'run_crawl', lambda *args, **kwargs: {'total_items': 1, 'status': 'success'})
    assert crawl_once.main(['--no-notifications']) == 0


@pytest.mark.parametrize('countries', ['', 'not-a-country', 'us,invalid'])
def test_crawl_once_rejects_bad_country_arguments_before_starting(monkeypatch, countries):
    from scripts import crawl_once
    monkeypatch.setattr(crawl_once, 'setup_logging', lambda: pytest.fail('Invalid args must not start a crawl'))
    with pytest.raises(SystemExit) as error:
        crawl_once.main(['--countries', countries])
    assert error.value.code == 2


def test_backup_keeps_newest(temp_db, insert, tmp_path):
    import scripts.backup_db as b
    insert([make_record("g", 1, days_ago(0))])
    out_dir = tmp_path / "bk"
    out_dir.mkdir()
    stem = config.DB_PATH.stem
    for d in ("2026-01-01_000000", "2026-01-08_000000", "2026-01-15_000000"):
        (out_dir / f"{stem}_{d}.db").write_bytes(b"old")
    manual = out_dir / f"{stem}_before_update_2026-01-01.db"
    manual.write_bytes(b"manual")
    new = b.backup(keep=2, backup_dir=out_dir)
    assert manual.read_bytes() == b"manual"
    remaining = sorted(p.name for p in out_dir.glob("*.db") if p != manual)
    assert remaining == [f"{stem}_2026-01-15_000000.db", new.name]
    n = sqlite3.connect(new).execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
    assert n == 1


def test_failed_backup_does_not_publish_or_rotate_files(tmp_path, monkeypatch):
    from scripts.backup_db import backup
    source = tmp_path / 'sample.db'
    source.write_bytes(b'invalid database')
    monkeypatch.setattr(config, 'DB_PATH', source)
    copies = tmp_path / 'backups'
    copies.mkdir()
    previous = copies / 'sample_2025-01-01_000000.db'
    previous.write_bytes(b'previous')
    with pytest.raises(sqlite3.DatabaseError):
        backup(keep=1, backup_dir=copies)
    assert list(copies.iterdir()) == [previous]
    assert previous.read_bytes() == b'previous'

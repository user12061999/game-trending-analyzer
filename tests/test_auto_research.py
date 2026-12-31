from datetime import timedelta

from app.services import auto_research as auto
from app.analytics.segments import get_segments, set_segments
from app.services.gameplay_scans import cached_scan
from tests.conftest import make_record


def test_after_crawl_uses_remaining_queue_only(insert, today, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app import config
    from app.services.crawl_service import CrawlService

    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)

    def crawl(countries=None, sources=None):
        insert([make_record('one', 1, today, genre='Games')])
        return {'total_items': 1}

    service = CrawlService(SimpleNamespace(run_full_crawl=crawl), analyzer=None, notifier=None)
    calls = []

    def fetch(self, game):
        calls.append(game['game_id'])
        return {'description': 'Solve puzzles to open the door.'}

    monkeypatch.setattr(auto.StoreClient, 'metadata', fetch)
    auto.configure(True)
    assert service.run_crawl(reason='scheduled')['total_items'] == 1
    assert auto.status()['found'] == 1
    assert service.run_crawl(reason='manual')['total_items'] == 1
    assert calls == ['one'] and auto.status()['used'] == 1


def test_opt_in_priority_and_budget(insert, today, monkeypatch):
    insert([make_record('top', 1, today, genre='Games'), make_record('up', 20, today, genre='Games'),
            make_record('up', 45, today-timedelta(days=1), genre='Games'),
            make_record('other', 2, today, genre='Games'), make_record('tagged', 3, today, genre='Games')])
    set_segments('tagged', ['Idle'], [])
    calls = []
    def fetch(self, g):
        calls.append(g['game_id'])
        if g['game_id'] == 'up':
            raise ValueError('No description')
        return {'description': 'Solve puzzles to open the door.'}
    monkeypatch.setattr(auto.StoreClient, 'metadata', fetch)
    monkeypatch.setattr(auto, 'INTERVAL', 0)
    monkeypatch.setattr(auto, 'BATCH', 2)
    monkeypatch.setattr(auto, 'DAILY', 3)
    assert auto.claim() is None
    auto.configure(True)
    token = auto.claim()
    assert token and not auto.claim()
    auto.run(token)
    assert calls == ['up', 'top']
    assert auto.status()['errors'] == 1 and auto.status()['found'] == 1
    assert cached_scan('mobile_appstore', 'us', 'top')
    assert not get_segments('top')['mechanics']
    auto.run(auto.claim())
    assert calls == ['up', 'top', 'other'] and not auto.claim()


def test_stop_between_games(insert, today, monkeypatch):
    insert([make_record(str(i), i, today, genre='Games') for i in (1, 2)])
    def fetch(self, g):
        auto.configure(False)
        return {'description': 'A quiet journey through a garden.'}
    monkeypatch.setattr(auto.StoreClient, 'metadata', fetch)
    monkeypatch.setattr(auto, 'INTERVAL', 0)
    auto.configure(True)
    auto.run(auto.claim())
    assert auto.status()['state'] == 'stopped' and auto.status()['used'] == 1

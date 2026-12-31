"""Crawler attempts cannot overwrite another chart or leave misleading manifests."""

from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app.crawlers.orchestrator import CrawlerOrchestrator
from app.database.db import get_db_connection
from app.services.chart_sources import record_chart_run
from tests.conftest import make_record


def source(kind="top_free", **changes):
    return {"platform": "mobile_appstore", "country": "us", "ranking_type": kind,
            "top_n": 2, "source_name": "crawler", "key": f"mobile_appstore:us:{kind}", **changes}


def rows(kind="top_free", games=("a", "b"), **changes):
    return [{**make_record(game, rank, date.today(), ranking_type=kind), **changes}
            for rank, game in enumerate(games, 1)]


def database_rows(table):
    conn = get_db_connection()
    try:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")]
    finally:
        conn.close()


@pytest.mark.parametrize("invalid", [
    {"country": "vn"}, {"platform": "mobile_googleplay"}, {"ranking_type": "top_grossing"},
    {"snapshot_date": (date.today() - timedelta(days=1)).isoformat()},
    {"rank_source": "search_results"}, {"source_country": "vn"}, {"period_type": "weekly"},
    {"rank": 3}, {"rank": True}, {"game_id": ""},
])
def test_wrong_scope_day_or_provenance_cannot_replace_observations(insert, invalid):
    previous = rows(games=("previous",))
    unrelated = rows("top_grossing", games=("unrelated",))
    insert(previous + unrelated)
    candidate = rows()
    candidate[1].update(invalid)
    count = CrawlerOrchestrator.__new__(CrawlerOrchestrator)._save_batch(
        candidate, "mobile_appstore", "us", "top_free", top_n=2)
    assert count == 0
    assert {row["game_id"] for row in database_rows("snapshots")} == {"previous", "unrelated"}
    manifest, = database_rows("chart_runs")
    assert manifest["snapshot_date"] == date.today().isoformat()
    assert manifest["platform"] == "mobile_appstore" and manifest["country"] == "us"
    assert manifest["ranking_type"] == "top_free" and manifest["status"] == "failed"
    assert not manifest["is_complete"] and manifest["items_count"] == 0
    assert database_rows("crawl_history")[0]["status"] == "failed"


@pytest.mark.parametrize("second_url", ["https://other.example/chart", ""])
def test_mixed_source_urls_fail_before_replacement(insert, second_url):
    insert(rows(games=("previous",)))
    candidate = rows(source_url="https://provider.example/chart")
    candidate[1]["source_url"] = second_url
    count = CrawlerOrchestrator.__new__(CrawlerOrchestrator)._save_batch(
        candidate, "mobile_appstore", "us", "top_free", top_n=2)
    assert count == 0
    assert [row["game_id"] for row in database_rows("snapshots")] == ["previous"]


def test_duplicate_ids_are_partial_and_manifest_counts_only_saved_observations(temp_db):
    crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
    assert crawler._save_batch(rows(games=("same", "same")), "mobile_appstore", "us", "top_free", top_n=2) == 1
    assert len(database_rows("snapshots")) == 1
    manifest, = database_rows("chart_runs")
    assert manifest["items_count"] == 1 and not manifest["is_complete"]
    assert database_rows("crawl_history")[0]["items_count"] == 1


def test_logging_failure_rolls_back_chart_and_records_the_failed_attempt(insert, monkeypatch):
    old = rows(games=("old-a", "old-b"))
    insert(old)
    record_chart_run(old, "mobile_appstore", "us", "top_free", 2)
    conn = get_db_connection()
    try:
        conn.execute("""CREATE TRIGGER reject_success_log BEFORE INSERT ON crawl_history
                        WHEN NEW.status='success' BEGIN SELECT RAISE(ABORT, 'simulated logging failure'); END""")
        conn.commit()
    finally:
        conn.close()
    crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
    crawler.app_store_crawler = SimpleNamespace(fetch_rankings=lambda **kwargs: rows())
    assert crawler.crawl_source(source()) == 0
    assert {row["game_id"] for row in database_rows("snapshots")} == {"old-a", "old-b"}
    manifest, = database_rows("chart_runs")
    assert manifest["status"] == "failed" and not manifest["is_complete"]
    attempt, = database_rows("crawl_history")
    assert attempt["status"] == "failed" and attempt["items_count"] == 0


def test_day_rollover_records_failure_for_requested_day_without_backdating_data(temp_db, monkeypatch):
    from app.crawlers import orchestrator as module
    requested = date.today()
    tomorrow = requested + timedelta(days=1)

    class Clock:
        calls = 0

        @classmethod
        def today(cls):
            cls.calls += 1
            return requested if cls.calls == 1 else tomorrow

    monkeypatch.setattr(module, "date", Clock)
    crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
    crawler.app_store_crawler = SimpleNamespace(fetch_rankings=lambda **kwargs: rows(snapshot_date=tomorrow.isoformat()))
    assert crawler.crawl_source(source()) == 0
    assert not database_rows("snapshots")
    manifest, = database_rows("chart_runs")
    assert manifest["snapshot_date"] == requested.isoformat() and manifest["status"] == "failed"


def test_run_full_crawl_recovers_failed_and_partial_sources_independently(temp_db, monkeypatch):
    from app.services import crawl_coverage
    specs = [source(), source("top_grossing")]
    monkeypatch.setattr(crawl_coverage, "expected_sources", lambda countries=None: [dict(item) for item in specs])
    round_number, requests = 0, []

    def fetch(country, ranking_type, limit):
        requests.append(ranking_type)
        if round_number == 0 and ranking_type == "top_grossing":
            raise httpx.ReadTimeout("simulated failure")
        return rows(ranking_type, games=("partial",) if round_number == 0 else ("current-a", "current-b"))

    crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
    crawler.app_store_crawler = SimpleNamespace(fetch_rankings=fetch)
    crawler.mobile_radar_crawler = SimpleNamespace(run_radar_update=lambda: {})
    first = crawler.run_full_crawl(countries=["us"], sources=specs)
    assert first["status"] == "partial" and first["sources_attempted"] == 2
    assert {row["ranking_type"]: row["status"] for row in first["coverage"]["sources"]} == {"top_free": "partial", "top_grossing": "failed"}
    round_number = 1
    repaired = crawler.run_full_crawl(countries=["us"], sources=specs)
    assert repaired["status"] == "success" and repaired["coverage"]["all_complete"]
    assert repaired["total_items"] == 4 and len(requests) == 4
    assert {row["game_id"] for row in database_rows("snapshots")} == {"current-a", "current-b"}
    assert len(database_rows("chart_runs")) == 2
    assert all(row["is_complete"] for row in database_rows("chart_runs"))


def test_actual_appstore_parser_and_orchestrator_persist_matching_provenance(temp_db, monkeypatch):
    from app.crawlers import app_store_crawler
    payload = {"feed": {"entry": [
        {"id": {"attributes": {"im:id": str(game)}}, "im:name": {"label": f"Game {game}"}}
        for game in (111, 222)]}}
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as remote:
        monkeypatch.setattr(app_store_crawler, "get_with_retry", lambda client, url: remote.get(url))
        crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
        crawler.app_store_crawler = app_store_crawler.AppStoreCrawler()
        assert crawler.crawl_source(source()) == 2
    manifest, = database_rows("chart_runs")
    observed = database_rows("snapshots")
    assert len(requests) == 1 and manifest["is_complete"]
    assert manifest["rank_source"] == "official_chart"
    assert all(row["source_url"] == manifest["source_url"] == str(requests[0].url) for row in observed)
    assert all(row["country"] == row["source_country"] == "us" for row in observed)


def test_legacy_steam_entry_point_records_each_failure_and_continues(temp_db):
    calls = []

    def failed(limit):
        calls.append("most_played")
        raise httpx.ReadTimeout("simulated failure")

    def activity(limit):
        calls.append("activity")
        return rows("activity", games=("730",), platform="pc_steam", country="global")

    crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
    crawler.steam_crawler = SimpleNamespace(fetch_most_played=failed, fetch_top_sellers=activity)
    assert crawler.crawl_steam() == 1
    assert calls == ["most_played", "activity"]
    manifests = {row["ranking_type"]: row for row in database_rows("chart_runs")}
    assert manifests["most_played"]["status"] == "failed"
    assert manifests["activity"]["status"] == "success"
    assert manifests["activity"]["rank_source"] == "activity_sample"


@pytest.mark.parametrize("change_during_fetch", [False, True])
def test_android_configuration_changes_cannot_be_saved_under_old_manifest(temp_db, monkeypatch, change_during_fetch):
    from app.services import android_source
    settings = {"enabled": True, "verified": True, "source_name": "Original provider",
                "feed_url": "https://feed.example/{country}/{ranking_type}/{date}",
                "source_url": "https://provider.example/chart", "top_n": 2,
                "countries": ["us"], "ranking_types": ["top_free"]}
    android_source.save_source_settings(settings)
    spec = source("external_top_free", platform="mobile_googleplay", source_name="android_feed",
                  config_hash=android_source.source_fingerprint(android_source.source_settings()))
    calls = []

    def fetch(country, kind):
        calls.append((country, kind))
        android_source.save_source_settings({"source_name": "Changed provider"})
        return rows("external_top_free", platform="mobile_googleplay", rank_source="external_chart",
                    source_url="https://provider.example/chart")

    if not change_during_fetch:
        android_source.save_source_settings({"source_name": "Changed provider"})
    monkeypatch.setattr(android_source, "fetch_chart", fetch)
    crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
    assert crawler.crawl_source(spec) == 0
    assert bool(calls) == change_during_fetch
    assert not database_rows("snapshots")
    manifest, = database_rows("chart_runs")
    assert manifest["status"] == "failed"
    assert manifest["config_hash"] == spec["config_hash"]
    assert "Cấu hình nguồn Android đã đổi" in manifest["error_message"]


@pytest.mark.parametrize("platform", ["mobile_appstore", "pc_steam"])
def test_missing_native_app_identity_leaves_rank_gap_instead_of_complete_chart(temp_db, monkeypatch, platform):
    from app.crawlers import app_store_crawler, steam_crawler
    apple = {"feed": {"entry": [
        {"im:name": {"label": "Missing ID"}},
        {"id": {"attributes": {"im:id": "111"}}, "im:name": {"label": "Valid game"}}]}}
    steam = {"response": {"ranks": [
        {"rank": 1, "concurrent_in_game": 500},
        {"rank": 2, "appid": 730, "concurrent_in_game": 400}]}}

    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=apple if platform == "mobile_appstore" else steam))) as remote:
        crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
        if platform == "mobile_appstore":
            monkeypatch.setattr(app_store_crawler, "get_with_retry", lambda client, url: remote.get(url))
            crawler.app_store_crawler = app_store_crawler.AppStoreCrawler()
            spec = source()
        else:
            monkeypatch.setattr(steam_crawler, "get_with_retry", lambda client, url: remote.get(url))
            monkeypatch.setattr(steam_crawler.SteamCrawler, "fetch_steamspy_metadata", lambda self: {})
            crawler.steam_crawler = steam_crawler.SteamCrawler()
            spec = source("most_played", platform="pc_steam", country="global")
        assert crawler.crawl_source(spec) == 1
    observed, = database_rows("snapshots")
    assert observed["rank"] == 2
    assert observed["game_id"] == ("ios_111" if platform == "mobile_appstore" else "730")
    manifest, = database_rows("chart_runs")
    assert not manifest["is_complete"] and manifest["items_count"] == 1

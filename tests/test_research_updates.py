"""Regression coverage for source recovery, verified radar, cited AI and watch notifications."""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config
from app.database.db import get_db_connection, save_upcoming_games, get_upcoming_game_by_id
from app.services.chart_sources import record_chart_run
from app.services.crawl_coverage import daily_coverage, expected_sources
from tests.conftest import make_record, days_ago
from app.data_quality import infer_rank_source


def _source_records(source, count=None):
    return [dict(make_record(f"{source['platform']}-{source['ranking_type']}-{rank}", rank, days_ago(0),
                             platform=source['platform'], country=source['country'], ranking_type=source['ranking_type']),
                 rank_source=infer_rank_source(source['platform'], source['ranking_type']),
                 source_url='https://source.example/chart')
            for rank in range(1, (source['top_n'] if count is None else count) + 1)]


@pytest.fixture
def client(temp_db, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main.crawl_service, "start_schedule", lambda *a, **k: None)
    monkeypatch.setattr(main.crawl_service, "catch_up_if_needed", lambda: False)
    monkeypatch.setattr(main.orchestrator.mobile_radar_crawler, "run_radar_update", lambda: {})
    with TestClient(main.app) as api:
        yield api


def test_recovery_selects_only_failed_partial_and_never_attempted_sources(temp_db, insert, monkeypatch):
    from app.services.crawl_service import CrawlService
    monkeypatch.setattr(config, "DATA_DIR", temp_db.parent)
    specs = expected_sources(["vn"])
    for index, source in enumerate(specs[:-1]):
        rows = _source_records(source, 0 if index == 0 else 1 if index == 2 else source['top_n'])
        insert(rows)
        record_chart_run(rows, source["platform"], source["country"], source["ranking_type"], source["top_n"],
                         status="failed" if index == 0 else "success", complete=index != 2)
    insert([make_record("untouched", 1, days_ago(0), country="us")])
    before = daily_coverage(["vn"])
    pending = {s["key"] for s in before["sources"] if s["status"] != "complete"}
    assert before["pending"] == 3

    class Collector:
        calls = []

        def run_full_crawl(self, countries=None, sources=None):
            self.calls.append({s["key"] for s in sources})
            for s in sources:
                from app.crawlers.orchestrator import CrawlerOrchestrator
                CrawlerOrchestrator()._save_batch(_source_records(s), s['platform'], s['country'],
                                                 s['ranking_type'], s['top_n'], s['source_name'])
            return {"total_items": len(sources)}

    collector = Collector()
    service = CrawlService(collector, None, None)
    monkeypatch.setattr(service, "_monitor_if_needed", lambda **kwargs: None)
    assert service.run_crawl(countries=["vn"], skip_if_done_today=True)["total_items"] == 3
    assert collector.calls == [pending]
    assert daily_coverage(["vn"])["all_complete"]
    assert service.run_crawl(countries=["vn"], skip_if_done_today=True) is None
    assert len(collector.calls) == 1
    conn = get_db_connection()
    assert conn.execute("SELECT rank FROM snapshots WHERE game_id='untouched'").fetchone()[0] == 1
    conn.close()


def test_lone_snapshot_and_yesterday_runs_do_not_complete_today(temp_db, insert):
    insert([make_record("g", 1, days_ago(0))])
    for source in expected_sources(["vn"]):
        record_chart_run([{"rank": 1}], source["platform"], source["country"], source["ranking_type"], source["top_n"],
                         complete=True, snapshot_date=days_ago(1).isoformat())
    assert daily_coverage(["vn"])["complete"] == 0


def test_search_sample_is_successful_but_partial_official_chart_needs_repair(temp_db):
    from app.database.db import save_snapshot_batch
    for platform, kind, count in (("mobile_googleplay", "search_free", 30), ("mobile_appstore", "top_free", 50)):
        rows = [dict(make_record('sample', 1, days_ago(0), platform=platform, country='vn', ranking_type=kind),
                     rank_source=infer_rank_source(platform, kind))]
        save_snapshot_batch(rows)
        record_chart_run(rows, platform, "vn", kind, count)
    sources = {s["key"]: s for s in daily_coverage(["vn"])["sources"]}
    assert sources["mobile_googleplay:vn:search_free"]["status"] == "complete"
    assert sources["mobile_appstore:vn:top_free"]["status"] == "partial"


def test_full_chart_refresh_removes_departed_games_and_preserves_other_charts(temp_db, insert):
    from app.crawlers.orchestrator import CrawlerOrchestrator
    orch = CrawlerOrchestrator()
    day = days_ago(0)
    insert([make_record("old", 1, day, country="vn"), make_record("history", 1, days_ago(1), country="vn"),
            make_record("other", 1, day, country="us")])
    orch._save_batch([make_record("a", 1, day, country="vn"), make_record("b", 2, day, country="vn")],
                     "mobile_appstore", "vn", "top_grossing", top_n=2)
    conn = get_db_connection()
    rows = {r[0] for r in conn.execute("SELECT game_id FROM snapshots")}
    conn.close()
    assert rows == {"a", "b", "history", "other"}


def test_partial_chart_does_not_inherit_stale_rows_from_earlier_attempt(temp_db, insert):
    from app.crawlers.orchestrator import CrawlerOrchestrator
    from app.services.chart_sources import chart_state
    insert([make_record("departed", 1, days_ago(0), country="vn")])
    CrawlerOrchestrator()._save_batch([make_record("current", 1, days_ago(0), country="vn")],
        "mobile_appstore", "vn", "top_grossing", top_n=2)
    state = chart_state({"game_id": "departed", "platform": "mobile_appstore", "country": "vn", "ranking_type": "top_grossing"})
    assert state["chart_status"] == "partial" and state["rank"] is None


def test_schema_upgrade_is_repeatable_and_preserves_existing_observations(temp_db, insert):
    from app.database.db import init_db
    insert([make_record("existing", 3, days_ago(0))])
    save_upcoming_games([_radar()])
    conn = get_db_connection()
    for table, columns in {
        "chart_runs": ("error_message", "config_hash"), "watch_targets": ("notify",),
        "deepseek_analysis_cache": ("evidence_json", "days"),
        "upcoming_mobile_games": ("verification_status", "source_url", "last_verified_at", "verification_notes", "is_user_edited", "original_title", "original_platform"),
    }.items():
        for column in columns:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    conn.commit()
    conn.close()
    init_db()
    init_db()
    conn = get_db_connection()
    assert conn.execute("SELECT rank FROM snapshots WHERE game_id='existing'").fetchone()[0] == 3
    assert conn.execute("SELECT verification_status FROM upcoming_mobile_games").fetchone()[0] == "unverified"
    conn.close()


def test_retry_api_validates_source_and_selects_android_only(client, monkeypatch):
    import app.routers.crawl as routes
    calls = []
    monkeypatch.setattr(routes.crawl_service, "run_crawl_async", lambda **kw: calls.append(kw) or True)
    assert client.post("/api/crawl/retry?source_key=not-a-source").status_code == 422
    assert client.post("/api/crawl?countries=invalid").status_code == 422
    assert not calls
    assert client.post("/api/crawl/retry?android_only=true").status_code == 200
    assert calls[0]["android_only"] and calls[0]["retry_missing"]


def _radar(**overrides):
    return {"title": "Source Game", "platform": "iOS / Android", "regions": "VN, US",
            "expected_release_date": (date.today() + timedelta(days=12)).isoformat(), **overrides}


def test_radar_requires_source_and_keeps_edits_across_crawls(client):
    assert client.post("/api/radar/entries", json=_radar(verification_status="verified")).status_code == 422
    created = client.post("/api/radar/entries", json=_radar()).json()
    assert created["countdown_days"] is None and not created["is_verified"]
    verified = client.put(f"/api/radar/entries/{created['id']}", json=_radar(
        verification_status="verified", source_url="https://publisher.example/announcement", verification_notes="Checked announcement")).json()
    assert verified["is_verified"] and verified["countdown_days"] == 12
    assert verified["last_verified_at"] == date.today().isoformat()
    save_upcoming_games([_radar(expected_release_date=(date.today() + timedelta(days=2)).isoformat())])
    retained = get_upcoming_game_by_id(created["id"])
    assert retained["countdown_days"] == 12
    assert retained["verification_notes"] == "Checked announcement"
    assert retained["hype_score"] is None


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://user:password@example.test/news"])
def test_radar_rejects_unsafe_sources(client, url):
    assert client.post("/api/radar/entries", json=_radar(source_url=url)).status_code == 422


def test_postponed_and_archived_radar_do_not_count_as_imminent(client):
    entry = _radar(verification_status="verified", source_url="https://publisher.example/news", status="POSTPONED")
    created = client.post("/api/radar/entries", json=entry).json()
    assert created["is_verified"] and created["countdown_days"] is None
    assert client.get("/api/radar/stats").json()["imminent_30d"] == 0
    assert client.put(f"/api/radar/entries/{created['id']}", json={**entry, "status": "RELEASED"}).status_code == 200
    assert client.get("/api/radar/upcoming").json()["games"] == []
    assert len(client.get("/api/radar/upcoming?include_archived=true").json()["games"]) == 1


def test_radar_rejects_future_verification_and_duplicate_entries(client):
    assert client.post("/api/radar/entries", json=_radar()).status_code == 201
    assert client.post("/api/radar/entries", json=_radar(title=" source game ")).status_code == 422
    assert client.post("/api/radar/entries", json=_radar(title="Other", verification_status="verified",
        source_url="https://publisher.example/news", last_verified_at=(date.today() + timedelta(days=1)).isoformat())).status_code == 422


def test_renaming_curated_radar_does_not_recreate_original_on_next_crawl(client):
    save_upcoming_games([_radar()])
    row = client.get("/api/radar/upcoming").json()["games"][0]
    assert client.put(f"/api/radar/entries/{row['id']}", json=_radar(title="Corrected Official Title")).status_code == 200
    save_upcoming_games([_radar()])
    rows = client.get("/api/radar/upcoming").json()["games"]
    assert [r["title"] for r in rows] == ["Corrected Official Title"]


def _review(conn, country, published, text):
    now = datetime.now().isoformat()
    conn.execute("""INSERT INTO store_reviews(game_id,platform,country,review_id,published_at,rating,content,
        source_url,first_seen_at,last_seen_at) VALUES ('ios_123','mobile_appstore',?,?,?,1,?, 'https://store.example/review',?,?)""",
        (country, text, published, text, now, now))


def test_deepseek_context_respects_period_market_and_chart(insert):
    from app.analytics.deepseek_analysis import build_context
    insert([make_record("ios_123", 10 - i, days_ago(d), country="vn") for i, d in enumerate((0, 6, 7, 29, 30, 89, 90))])
    insert([make_record("ios_123", 1, days_ago(0), country="us"),
            make_record("ios_123", 2, days_ago(0), country="vn", ranking_type="top_free")])
    conn = get_db_connection()
    _review(conn, "vn", days_ago(1).isoformat(), "in period")
    _review(conn, "vn", days_ago(31).isoformat(), "too old")
    _review(conn, "us", days_ago(1).isoformat(), "other country")
    _review(conn, "vn", (date.today() + timedelta(days=1)).isoformat(), "future")
    conn.commit()
    conn.close()
    context = build_context({"game_id": "ios_123", "platform": "mobile_appstore", "country": "vn",
                             "ranking_type": "top_grossing", "snapshot_date": date.today().isoformat()}, days=30)
    assert len(context["rank_history"]) == 4
    assert [r["content"] for r in context["recent_reviews"]] == ["in period"]
    assert context["history_coverage"] == [{"days": 7, "days_observed": 2}, {"days": 30, "days_observed": 4}]
    assert len(context["evidence"]) == 5


def test_deepseek_filters_invented_citations_and_persists_refresh_history(client, insert, monkeypatch):
    from app.analytics import deepseek_analysis as ai
    insert([make_record("ios_123", 3, days_ago(0), country="vn")])
    monkeypatch.setattr(ai.llm_client, "deepseek_settings", lambda: {"has_key": True, "model": "test"})
    calls = []

    def generate(prompt, model=None):
        calls.append(prompt)
        conn = get_db_connection()
        snapshot_id = conn.execute("SELECT id FROM snapshots LIMIT 1").fetchone()[0]
        conn.close()
        return {"summary": "Observed", "findings": [
            {"text": "Rank 3", "kind": "observation", "evidence_ids": [f"snapshot:{snapshot_id}", "invented:1"]},
            {"text": "Unsupported", "kind": "observation", "evidence_ids": ["invented:2"]}],
            "actions": ["Check source"], "data_gaps": [], "confidence": "low"}

    monkeypatch.setattr(ai.llm_client, "generate_deepseek_json", generate)
    request = {"game_id": "ios_123", "platform": "mobile_appstore", "country": "vn",
               "ranking_type": "top_grossing", "topic": "market_position", "days": 30}
    first = client.post("/api/deepseek/analyze", json=request).json()
    assert len(first["analysis"]["findings"][0]["evidence_ids"]) == 1
    assert first["analysis"]["findings"][1]["kind"] == "hypothesis"
    assert client.post("/api/deepseek/analyze", json=request).json()["cache_hit"]
    assert len(calls) == 1
    client.post("/api/deepseek/analyze", json={**request, "force_refresh": True})
    assert len(calls) == 2
    history = client.get("/api/deepseek/history", params={k: request[k] for k in ("game_id", "platform", "country", "ranking_type")}).json()
    assert len(history) == 2
    restored = client.get(f"/api/deepseek/history/{history[0]['id']}").json()
    assert restored["from_history"] and restored["evidence"] == first["evidence"]
    assert len(calls) == 2
    assert client.post("/api/deepseek/analyze", json={**request, "days": 365}).status_code == 422
    assert client.post("/api/deepseek/analyze", json={**request, "target_date": "not-a-date"}).status_code == 422


def _source(**overrides):
    return {"enabled": True, "source_name": "Licensed feed", "feed_url": "https://feed.example/{country}/{ranking_type}/{date}.csv",
            "source_url": "https://provider.example/charts/{country}/{ranking_type}", "countries": ["vn"],
            "ranking_types": ["top_free"], "top_n": 2, "verified": True, "token": "example-secret", **overrides}


def _csv(country="vn", kind="top_free", day=None, ranks=(1, 2)):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["snapshot_date", "country", "ranking_type", "rank", "game_id", "title"])
    for rank in ranks:
        writer.writerow([day or date.today().isoformat(), country, kind, rank, f"com.example.game{rank}", f"Game {rank}"])
    return output.getvalue()


def test_android_config_hides_preserves_and_clears_token(client):
    response = client.put("/api/intelligence/android/source", json=_source())
    assert response.status_code == 200
    assert response.json()["has_token"] and "example-secret" not in response.text
    public = client.get("/api/intelligence/android/source").json()
    assert "token" not in public
    client.put("/api/intelligence/android/source", json={k: v for k, v in _source(source_name="Renamed").items() if k != "token"})
    from app.services.android_source import source_settings
    assert source_settings()["token"] == "example-secret"
    assert not client.put("/api/intelligence/android/source", json=_source(token="")).json()["has_token"]


@pytest.mark.parametrize("settings", [{"verified": False}, {"feed_url": "https://feed.example/{token}"},
                                      {"feed_url": "https://user:pass@feed.example/data"}, {"countries": ["global"]}])
def test_android_config_rejects_invalid_source_contract(client, settings):
    assert client.put("/api/intelligence/android/source", json=_source(**settings)).status_code == 422


@pytest.mark.parametrize("arguments", [{"country": "us"}, {"kind": "top_grossing"}, {"day": "2020-01-01"}, {"ranks": (1,)}])
def test_android_rejects_wrong_market_period_type_or_partial_chart(temp_db, arguments):
    from app.services.android_source import fetch_chart, save_source_settings
    save_source_settings(_source())
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=_csv(**arguments)))) as remote:
        with pytest.raises(ValueError):
            fetch_chart("vn", "external_top_free", client=remote)


def test_android_feed_saves_external_ranks_and_keeps_search_history(temp_db, insert, monkeypatch):
    from app.services import android_source
    from app.crawlers.orchestrator import CrawlerOrchestrator
    android_source.save_source_settings(_source())
    search = make_record("gp_com.search.game", 1, days_ago(0), platform="mobile_googleplay", country="vn", ranking_type="search_free")
    insert([search])
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers["authorization"] == "Bearer example-secret"
        return httpx.Response(200, text=_csv())

    actual_fetch = android_source.fetch_chart
    with httpx.Client(transport=httpx.MockTransport(handler)) as remote:
        monkeypatch.setattr(android_source, "fetch_chart", lambda country, kind: actual_fetch(country, kind, client=remote))
        source = next(s for s in expected_sources() if s["source_name"] == "android_feed")
        assert CrawlerOrchestrator().crawl_source(source) == 2
    assert len(requests) == 1
    conn = get_db_connection()
    rows = [dict(r) for r in conn.execute("SELECT * FROM snapshots WHERE ranking_type='external_top_free'")]
    assert conn.execute("SELECT COUNT(*) FROM snapshots WHERE ranking_type='search_free'").fetchone()[0] == 1
    conn.close()
    assert len(rows) == 2 and all(r["rank_source"] == "external_chart" for r in rows)
    assert all(r["source_url"] == "https://provider.example/charts/vn/top_free" for r in rows)
    assert next(s for s in daily_coverage()["sources"] if s["source_name"] == "android_feed")["status"] == "complete"
    android_source.save_source_settings(_source(source_name="Different provider"))
    assert next(s for s in daily_coverage()["sources"] if s["source_name"] == "android_feed")["status"] == "missing"


def test_android_auth_error_keeps_previous_data_and_does_not_leak_credentials(temp_db, insert, monkeypatch):
    from app.services import android_source
    from app.crawlers.orchestrator import CrawlerOrchestrator
    android_source.save_source_settings(_source())
    insert([make_record("gp_com.example.game", 1, days_ago(0), platform="mobile_googleplay", country="vn", ranking_type="external_top_free")])
    original = android_source.fetch_chart
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(403, text="example-secret"))) as remote:
        monkeypatch.setattr(android_source, "fetch_chart", lambda country, kind: original(country, kind, client=remote))
        source = next(s for s in expected_sources() if s["source_name"] == "android_feed")
        assert CrawlerOrchestrator().crawl_source(source) == 0
    conn = get_db_connection()
    assert conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 1
    error = conn.execute("SELECT error_message FROM chart_runs").fetchone()[0]
    conn.close()
    assert "example-secret" not in error and "feed.example" not in error


def _watch_change(kind="update", country="vn", ranking_type="top_grossing", now=None):
    from app.services.watch_targets import upsert_target
    from app.services.watch_monitor import _change
    target = upsert_target({"game_id": "ios_123", "title": "Test <Game> & Co", "platform": "mobile_appstore",
                            "country": country, "ranking_type": ranking_type})
    conn = get_db_connection()
    _change(conn, target, kind, "1", "2", "New <version>", "https://publisher.example/update", now or datetime.now().isoformat())
    conn.commit()
    conn.close()
    return target


@pytest.fixture
def notifier(temp_db, monkeypatch):
    from app.notifications.notifier import AlertNotifier
    instance = AlertNotifier()
    instance.save_config({"discord_webhook_url": "https://discord.example/webhook", "telegram_bot_token": "test", "telegram_chat_id": "test",
                          "enable_watchlist_alerts": True})
    instance.sent = []
    monkeypatch.setattr(instance, "send_discord_message", lambda **kwargs: instance.sent.append(("discord", kwargs["description"])) or True)
    monkeypatch.setattr(instance, "send_telegram_message", lambda *args, **kwargs: instance.sent.append(("telegram", args[2] if args else kwargs["text"])) or True)
    return instance


def test_watchlist_retries_only_failed_channel_and_escapes_text(notifier, monkeypatch):
    from app.notifications.alert_engine import AlertEngine
    _watch_change()
    engine = AlertEngine(notifier)
    cfg = notifier.get_config()
    monkeypatch.setattr(notifier, "send_telegram_message", lambda *args, **kwargs: False)
    assert engine.send_watchlist_alerts(cfg)["sent"] == 1
    telegram = []
    monkeypatch.setattr(notifier, "send_telegram_message", lambda token, chat, text: telegram.append(text) or True)
    assert engine.send_watchlist_alerts(cfg)["sent"] == 1
    assert engine.send_watchlist_alerts(cfg)["sent"] == 0
    assert len(notifier.sent) == 1 and len(telegram) == 1
    assert "Test &lt;Game&gt; &amp; Co" in telegram[0] and "New &lt;version&gt;" in telegram[0]


def test_radar_alert_keeps_manual_verification_and_unknown_countdown_explicit(notifier):
    assert notifier.dispatch_radar_threat_alert({"title": "Game", "threat_level": "HIGH", "data_source": "manual",
        "is_verified": True, "expected_release_date": date.today().isoformat(), "countdown_days": None,
        "source_url": "https://publisher.example/news", "tactical_advice": "Check sources"})
    messages = "\n".join(text for _, text in notifier.sent)
    assert "None" not in messages and "App Store" not in messages
    assert "không có countdown xác minh" in messages
    assert "người dùng biên tập" in messages


def test_watchlist_respects_target_settings_age_and_global_switch(notifier):
    from app.notifications.alert_engine import AlertEngine
    target = _watch_change()
    _watch_change(country="us", now=(datetime.now() - timedelta(days=1)).isoformat())
    engine = AlertEngine(notifier)
    cfg = notifier.get_config()
    assert engine.send_watchlist_alerts({**cfg, "enable_watchlist_alerts": False})["skipped"] == "disabled"
    conn = get_db_connection()
    conn.execute("UPDATE watch_targets SET notify=0 WHERE id=?", (target["id"],))
    conn.commit()
    conn.close()
    assert engine.send_watchlist_alerts(cfg)["sent"] == 0
    assert not notifier.sent


def test_shared_version_change_is_one_event_per_market_and_concurrent_checks_do_not_duplicate(notifier):
    from app.notifications.alert_engine import AlertEngine
    _watch_change(ranking_type="top_free")
    _watch_change(ranking_type="top_grossing")
    engine = AlertEngine(notifier)
    cfg = {**notifier.get_config(), "discord_webhook_url": ""}
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: engine.send_watchlist_alerts(cfg), range(2)))
    assert sum(r["sent"] for r in results) == 1
    assert len(notifier.sent) == 1


def test_manual_monitor_refresh_sends_changes_after_baseline(temp_db, monkeypatch):
    from app.services.watch_targets import upsert_target
    from app.services.watch_monitor import refresh_watchlist
    from app.notifications.notifier import AlertNotifier
    upsert_target({"game_id": "ios_123", "title": "Game", "platform": "mobile_appstore", "country": "vn", "ranking_type": "top_free"})
    notifier = AlertNotifier()
    notifier.save_config({"enable_watchlist_alerts": True, "telegram_bot_token": "test", "telegram_chat_id": "test"})
    sent = []
    monkeypatch.setattr(AlertNotifier, "send_telegram_message", lambda self, token, chat, text: sent.append(text) or True)

    class Store:
        version = "1"

        def metadata(self, target):
            return {"title": "Game", "version": self.version, "source_url": "https://store.example/game"}

        def reviews(self, target):
            return []

    store = Store()
    assert refresh_watchlist(client=store)["alerts"]["sent"] == 0
    store.version = "2"
    assert refresh_watchlist(client=store)["alerts"]["sent"] == 1
    assert len(sent) == 1

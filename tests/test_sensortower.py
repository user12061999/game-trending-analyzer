"""Tests for Sensor Tower features: Top Publishers, Movers Matrix, Unified App Overview, ASO Keywords, Ad Creatives, Listing Snapshots."""

from datetime import date, timedelta
from fastapi.testclient import TestClient

from app.analytics import aso_keyword_tracker, sensortower_intel
from app.services import watch_monitor
from tests.conftest import days_ago, make_record


def test_top_publishers_and_portfolio_deduplicate_and_exclude_search(insert):
    today = days_ago(0)
    r1 = make_record("ios_1", 1, today, platform="mobile_appstore", country="us", ranking_type="top_grossing", title="Alpha Clash")
    r1["developer"] = "Super Studio"
    # Same game also on Top Free in US: should NOT double-count revenue
    r2 = make_record("ios_1", 3, today, platform="mobile_appstore", country="us", ranking_type="top_free", title="Alpha Clash")
    r2["developer"] = "Super Studio"
    r3 = make_record("ios_2", 5, today, platform="mobile_appstore", country="vn", ranking_type="top_grossing", title="Beta Merge")
    r3["developer"] = "Super Studio"
    # Google Play search result must be excluded from Top Publishers official charts
    r_gp = make_record("gp_3", 1, today, platform="mobile_googleplay", country="us", ranking_type="top_grossing", title="Search Only")
    r_gp["developer"] = "Search Dev"
    insert([r1, r2, r3, r_gp])

    board = sensortower_intel.get_top_publishers(target_date=today.isoformat())
    devs = [p["developer"] for p in board["publishers"]]
    assert devs == ["Super Studio"]
    pub = board["publishers"][0]
    assert pub["unique_games"] == 2
    assert pub["chart_appearances"] == 3
    assert pub["revenue_markets_estimated"] == 2  # (ios_1, us) + (ios_2, vn), not 3
    assert pub["best_rank"] == 1

    portfolio = sensortower_intel.get_publisher_portfolio("Super Studio", target_date=today.isoformat())
    assert portfolio["summary"]["unique_games"] == 2
    assert len(portfolio["country_footprint"]) == 2


def test_movers_matrix_splits_gainers_losers_newcomers(insert):
    today = days_ago(0)
    gainer = make_record("ios_g", 4, today, title="Climber")
    loser = make_record("ios_l", 35, today, title="Dropper")
    newcomer = make_record("ios_n", 2, today, title="Newcomer")
    newcomer["is_new_entry"] = 1
    # Search results should be excluded
    gp = make_record("gp_x", 1, today, platform="mobile_googleplay", title="GP Search")
    gp["rank_change_day"] = 40
    insert([make_record('ios_g', 23, days_ago(1)), make_record('ios_l', 21, days_ago(1)),
            make_record('gp_x', 41, days_ago(1), platform='mobile_googleplay'),
            gainer, loser, newcomer, gp])

    res = sensortower_intel.get_movers_matrix(target_date=today.isoformat())
    assert [x["game_id"] for x in res["gainers"]] == ["ios_g"]
    assert [x["game_id"] for x in res["losers"]] == ["ios_l"]
    assert [x["game_id"] for x in res["newcomers"]] == ["ios_n"]


def test_unified_app_overview_links_and_listing_snapshots(insert, temp_db):
    today = days_ago(0)
    ios_rec = make_record("ios_100", 2, today, platform="mobile_appstore", country="us", title="Epic Hero: Legend")
    ios_rec["developer"] = "Hero Lab"
    gp_rec = make_record("gp_com.hero.epic", 4, today, platform="mobile_googleplay", country="vn", title="Epic Hero - Idle")
    gp_rec["developer"] = "Hero Lab"
    insert([ios_rec, gp_rec])

    # Before linking, suggested_links should surface the cross-store normalized match
    pre = sensortower_intel.get_unified_app_overview("ios_100", target_date=today.isoformat())
    assert [s["game_id"] for s in pre["suggested_links"]] == ["gp_com.hero.epic"]

    # Link iOS + Android
    sensortower_intel.link_cross_store_games(ios_game_id="ios_100", android_game_id="gp_com.hero.epic", label="Epic Hero")

    class FakeClient:
        calls = 0

        def metadata(self, target):
            self.calls += 1
            if self.calls == 1:
                return {
                    "title": "Epic Hero",
                    "version": "1.0.0",
                    "icon_url": "https://img.test/icon1.png",
                    "screenshot_urls": ["https://img.test/a.png"],
                    "release_notes": "Initial launch",
                    "iap_summary": "$0.99 - $99.99",
                    "price_str": "Free",
                    "source_url": "https://itunes.apple.com/lookup?id=100",
                }
            return {
                "title": "Epic Hero",
                "version": "1.1.0",
                "icon_url": "https://img.test/icon2.png",
                "screenshot_urls": ["https://img.test/a.png", "https://img.test/b.png"],
                "release_notes": "Added Co-op Boss",
                "iap_summary": "$0.99 - $99.99",
                "price_str": "Free",
                "source_url": "https://itunes.apple.com/lookup?id=100",
            }

    client = FakeClient()
    watch_monitor.capture_listing_snapshot("ios_100", "mobile_appstore", "us", client=client)
    cap2 = watch_monitor.capture_listing_snapshot("ios_100", "mobile_appstore", "us", client=client)
    assert "Thay đổi Icon ứng dụng trên Store" in cap2["changes_detected"]
    assert "Cập nhật bộ ảnh Gameplay / Screenshots trên Store" in cap2["changes_detected"]

    unified = sensortower_intel.get_unified_app_overview("ios_100", target_date=today.isoformat())
    assert set(unified["linked_ids"]) == {"ios_100", "gp_com.hero.epic"}
    assert len(unified["country_footprint"]) == 2
    assert len(unified["listing_history"]) == 2
    assert "Đổi Icon" in unified["listing_history"][0]["detected_changes"]


def test_aso_keyword_tracker_and_share_of_voice(temp_db, monkeypatch):
    kw = aso_keyword_tracker.add_keyword("idle rpg", platform="mobile_appstore", country="vn", target_game_id="ios_22")
    assert kw["keyword"] == "idle rpg"

    day1 = (date.today() - timedelta(days=1)).isoformat()
    day2 = date.today().isoformat()

    monkeypatch.setattr(
        aso_keyword_tracker,
        "_search_appstore",
        lambda k, c, limit=50: [
            {"rank": 1, "game_id": "ios_11", "title": "Top Idle", "developer": "Studio A", "icon_url": "", "store_url": "https://apps.apple.com/11", "source_url": "https://itunes.apple.com"},
            {"rank": 5, "game_id": "ios_22", "title": "My Idle", "developer": "Studio B", "icon_url": "", "store_url": "https://apps.apple.com/22", "source_url": "https://itunes.apple.com"},
        ],
    )
    aso_keyword_tracker.refresh_keyword(kw["id"], snapshot_date=day1)

    monkeypatch.setattr(
        aso_keyword_tracker,
        "_search_appstore",
        lambda k, c, limit=50: [
            {"rank": 1, "game_id": "ios_11", "title": "Top Idle", "developer": "Studio A", "icon_url": "", "store_url": "https://apps.apple.com/11", "source_url": "https://itunes.apple.com"},
            {"rank": 2, "game_id": "ios_22", "title": "My Idle", "developer": "Studio B", "icon_url": "", "store_url": "https://apps.apple.com/22", "source_url": "https://itunes.apple.com"},
        ],
    )
    aso_keyword_tracker.refresh_keyword(kw["id"], snapshot_date=day2)

    report = aso_keyword_tracker.get_keyword_report(kw["id"])
    assert report["latest_date"] == day2
    target_row = [r for r in report["results"] if r["game_id"] == "ios_22"][0]
    assert target_row["rank"] == 2 and target_row["rank_change"] == 3 and target_row["is_target"] is True
    assert report["share_of_voice"][0]["developer"] == "Studio A"
    assert len(report["history"]) == 2


def test_ad_creatives_and_sensortower_endpoints(insert, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main.crawl_service, "start_schedule", lambda *a, **k: None)
    monkeypatch.setattr(main.crawl_service, "catch_up_if_needed", lambda: False)
    monkeypatch.setattr(main.orchestrator.mobile_radar_crawler, "run_radar_update", lambda: {})

    today = days_ago(0)
    rec = make_record("ios_55", 1, today, title="Ad Hero")
    rec["developer"] = "Ad Studio"
    insert([rec])

    with TestClient(main.app) as client:
        assert client.get("/api/st/publishers").status_code == 200
        assert client.get("/api/st/movers").status_code == 200
        assert client.get("/api/st/app/ios_55/unified").status_code == 200
        assert client.get("/api/st/ad-library/links?title=Ad+Hero").status_code == 200

        bad = client.post("/api/st/ad-creatives", json={
            "game_title": "Ad Hero", "network": "Meta", "format": "Video",
            "observed_on": today.isoformat(), "source_url": "not-a-url"
        })
        assert bad.status_code == 422

        ok = client.post("/api/st/ad-creatives", json={
            "game_id": "ios_55", "game_title": "Ad Hero", "network": "Meta Ad Library",
            "format": "Video", "observed_on": today.isoformat(),
            "source_url": "https://www.facebook.com/ads/library/?id=123",
            "hook_text": "Boss level 1 vs 99"
        })
        assert ok.status_code == 201
        cid = ok.json()["id"]
        listed = client.get("/api/st/ad-creatives").json()["creatives"]
        assert len(listed) == 1 and listed[0]["hook_text"] == "Boss level 1 vs 99"
        assert client.delete(f"/api/st/ad-creatives/{cid}").status_code == 200


def test_aso_batch_refresh_and_deduplicated_alerts(temp_db, monkeypatch):
    from datetime import datetime
    from app.notifications.alert_engine import AlertEngine
    from app.notifications.notifier import AlertNotifier
    from app.database.db import get_db_connection

    kw1 = aso_keyword_tracker.add_keyword("puzzle blitz", platform="mobile_appstore", country="vn", target_game_id="ios_77")
    kw2 = aso_keyword_tracker.add_keyword("bad keyword", platform="mobile_appstore", country="us", target_game_id="")

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    today_d = date.today()
    today_s = today_d.isoformat()

    # Seed yesterday rank #10 for kw1
    monkeypatch.setattr(
        aso_keyword_tracker,
        "_search_appstore",
        lambda k, c, limit=50: [
            {"rank": 10, "game_id": "ios_77", "title": "Puzzle Blitz", "developer": "Puz Studio", "icon_url": "https://img.test/p.png", "store_url": "https://apps.apple.com/77", "source_url": "https://itunes.apple.com"},
        ],
    )
    aso_keyword_tracker.refresh_keyword(kw1["id"], snapshot_date=yesterday)

    # Today: kw1 jumps from #10 -> #4 (+6), kw2 fails; kw1 should NOT be re-run if skip_if_done_today=True on second pass
    def fake_search(k, c, limit=50):
        if k == "bad keyword":
            raise RuntimeError("Network glitch")
        return [
            {"rank": 4, "game_id": "ios_77", "title": "Puzzle Blitz", "developer": "Puz Studio", "icon_url": "https://img.test/p.png", "store_url": "https://apps.apple.com/77", "source_url": "https://itunes.apple.com"},
        ]

    monkeypatch.setattr(aso_keyword_tracker, "_search_appstore", fake_search)
    summary = aso_keyword_tracker.refresh_all_keywords(snapshot_date=today_s, skip_if_done_today=True)
    assert summary["total"] == 2 and summary["refreshed"] == 1 and summary["failed"] == 1 and summary["skipped"] == 0

    summary2 = aso_keyword_tracker.refresh_all_keywords(snapshot_date=today_s, skip_if_done_today=True)
    assert summary2["skipped"] == 1 and summary2["refreshed"] == 0

    sent_msgs = []
    notifier = AlertNotifier()
    monkeypatch.setattr(notifier, "broadcast", lambda **kwargs: sent_msgs.append(kwargs) or {"discord": True, "telegram": False})
    engine = AlertEngine(notifier)
    cfg = {"discord_webhook_url": "https://discord.example/hook", "enable_aso_alerts": True, "aso_rank_threshold": 3}

    first_alert = engine.send_aso_alerts(cfg, today=today_d)
    assert first_alert == {"sent": 1, "candidates": 1}
    assert len(sent_msgs) == 1
    assert "#10 → #4 (+6 bậc)" in sent_msgs[0]["discord_description"]

    # Deduped on repeat call same day
    second_alert = engine.send_aso_alerts(cfg, today=today_d)
    assert second_alert == {"sent": 0, "candidates": 1}
    assert len(sent_msgs) == 1

    # Also verify listing changes (icon/screenshots) respect track_updates=1 when track_rank=0
    conn = get_db_connection()
    try:
        conn.execute(
            """INSERT INTO watch_targets (game_id, title, platform, country, ranking_type, active, track_updates, track_rank, notify, created_at)
               VALUES ('ios_77', 'Puzzle Blitz', 'mobile_appstore', 'vn', 'top_grossing', 1, 1, 0, 1, ?)""",
            (datetime.now().isoformat(),),
        )
        tid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """INSERT INTO watch_changes (target_id, game_id, title, platform, country, kind, observed_at, before_value, after_value, summary, source_url, dedup_key)
               VALUES (?, 'ios_77', 'Puzzle Blitz', 'mobile_appstore', 'vn', 'listing', ?, '"old"', '"new"', 'Thay đổi Icon ứng dụng trên Store', 'https://apps.apple.com/77', 'k_listing_1')""",
            (tid, f"{today_s}T09:00:00"),
        )
        conn.commit()
    finally:
        conn.close()

    wl_msgs = []
    monkeypatch.setattr(notifier, "send_discord_message", lambda **kwargs: wl_msgs.append(kwargs) or True)
    wl_res = engine.send_watchlist_alerts({"discord_webhook_url": "https://discord.example/hook", "enable_watchlist_alerts": True}, today=today_d)
    assert wl_res["sent"] == 1
    assert "Thay đổi Icon ứng dụng trên Store" in wl_msgs[0]["description"]

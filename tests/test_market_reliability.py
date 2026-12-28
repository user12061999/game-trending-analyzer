"""Regression cases for provenance, chart boundaries, aggregation and evidence."""

from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.analytics import calibration
from app.analytics.ai_analyst import AIAnalyst
from app.analytics.market_signals import MarketSignals
from app.analytics.report_generator import ReportGenerator
from app.analytics.revenue_estimator import RevenueEstimator
from app.analytics.revenue_history_engine import RevenueHistoryEngine
from app.analytics.trend_analyzer import TrendAnalyzer
from app.database import db
from app.routers.research import router
from app.services.chart_sources import record_chart_run
from tests.conftest import days_ago, make_record


def test_single_observation_is_not_backfilled(insert):
    insert([make_record("one", 12, days_ago(0))])
    history = TrendAnalyzer().get_game_history("one")
    assert len(history) == 1
    assert history[0]["rank"] == 12
    assert not history[0].get("is_simulated")


def test_history_uses_recent_calendar_window_and_one_chart(insert):
    insert([make_record("g", 50 - i, days_ago(40 - i), country="vn") for i in range(41)])
    insert([make_record("g", 1, days_ago(0), country="us"),
            make_record("g", 2, days_ago(0), country="vn", ranking_type="top_free")])
    history = TrendAnalyzer().get_game_history("g", 3, country="vn", ranking_type="top_grossing")
    assert [p["snapshot_date"] for p in history] == [days_ago(i).isoformat() for i in (2, 1, 0)]
    assert [p["rank"] for p in history] == [12, 11, 10]
    details = TrendAnalyzer().get_game_details("g", country="vn", ranking_type="top_free")
    assert details["stats"]["best_rank"] == 2
    assert details["stats"]["days_tracked"] == 1


def test_missing_history_day_stays_null(insert):
    insert([make_record("g", 10, days_ago(2)), make_record("g", 8, days_ago(0))])
    history = TrendAnalyzer().get_game_history("g")
    assert history[1]["is_missing"] is True
    assert history[1]["rank"] is None and history[1]["player_count"] is None


def test_kpis_deduplicate_games_and_genres_exclude_discovery(insert):
    insert([make_record("a", 1, days_ago(0)), make_record("a", 2, days_ago(0), country="vn"),
            make_record("b", 3, days_ago(0), platform="mobile_googleplay", genre="RPG")])
    analyzer = TrendAnalyzer()
    overview = analyzer.get_market_overview()
    assert overview["total_tracked"] == 2
    assert overview["snapshot_records"] == 3
    assert overview["chart_entries"] == 2 and overview["discovery_entries"] == 1
    assert {p["country"] for p in overview["top_mobile_grossing"]} == {"us"}
    assert analyzer.get_genre_distribution() == [{"genre": "Puzzle", "count": 1, "share_pct": 100.0, "basis": "unique_games_in_tracked_sample"}]


def test_search_cannot_become_financial_estimate_or_market_signal(insert):
    records = [make_record("gp_game", rank, days_ago(3 - i), platform="mobile_googleplay") for i, rank in enumerate((30, 20, 10, 1))]
    records[-1]["rank_change_day"] = 20
    insert(records)
    analyzer = TrendAnalyzer()
    assert analyzer.get_market_overview()["rising_games"] == []
    assert MarketSignals.get_sustained_breakouts() == []
    assert analyzer.get_rankings(platform="mobile_googleplay", ranking_type="top_grossing") == []
    record = analyzer.get_rankings(platform="mobile_googleplay", ranking_type="search_grossing")[0]
    assert record["rank_source"] == "search_results"
    assert record["estimated_revenue_daily"] is None
    history = RevenueHistoryEngine.get_game_revenue_history("gp_game")
    assert history["status"] == "unavailable" and history["timeline"] == []
    assert RevenueHistoryEngine.get_game_revenue_history("missing")["timeline"] == []


def test_google_play_has_no_fabricated_rating_installs_or_global_chart(monkeypatch):
    from app.crawlers import google_play_crawler as module
    calls = []
    def fake_search(*args, **kwargs):
        calls.append(kwargs)
        return [{"appId": "com.test.game", "title": "Game"}]
    monkeypatch.setattr(module, "search", fake_search)
    crawler = module.GooglePlayCrawler()
    row = crawler.fetch_rankings("vn", "top_grossing")[0]
    assert row["ranking_type"] == "search_grossing" and row["rank_source"] == "search_results"
    assert row["score"] is None and row["estimated_downloads"] is None
    assert row["source_country"] == "vn" and row["source_query"]
    assert crawler.fetch_rankings("global") == []
    assert len(calls) == 1


def test_app_store_rss_does_not_invent_a_rating(monkeypatch):
    from app.crawlers import app_store_crawler as module
    class Response:
        status_code = 200
        def json(self):
            return {"feed": {"entry": [{"id": {"attributes": {"im:id": "123"}}, "im:name": {"label": "Game"}}]}}
    monkeypatch.setattr(module, "get_with_retry", lambda *a, **k: Response())
    row = module.AppStoreCrawler().fetch_rankings()[0]
    assert row["score"] is None and row["score_source"] == "unavailable"
    assert row["rank_source"] == "official_chart"


def test_legacy_migration_preserves_raw_values_but_hides_unverified_defaults(insert):
    insert([make_record("legacy", 1, days_ago(0), platform="mobile_googleplay", country="global")])
    conn = db.get_db_connection()
    for column in ("rank_source", "score_source", "source_country"):
        conn.execute(f"ALTER TABLE snapshots DROP COLUMN {column}")
    conn.commit()
    conn.close()
    db.init_db()
    db.init_db()  # migrations are repeatable
    conn = db.get_db_connection()
    raw = dict(conn.execute("SELECT * FROM snapshots").fetchone())
    conn.close()
    assert raw["score"] == 4.5  # never discard the original value
    assert raw["source_country"] == "us" and raw["rank_source"] == "search_results"
    assert TrendAnalyzer().get_game_details("legacy")["game"]["score"] is None
    import csv
    import io
    exported = next(csv.DictReader(io.StringIO(ReportGenerator().export_to_csv())))
    assert exported["score"] == "" and exported["rank_source"] == "search_results"


def test_refresh_updates_collection_time(insert):
    first = make_record("refresh", 3, days_ago(0))
    insert([first])
    insert([{**first, "snapshot_time": first["snapshot_date"] + " 18:00:00", "rank": 2}])
    assert TrendAnalyzer().get_game_details("refresh")["game"]["snapshot_time"].endswith("18:00:00")


def test_revenue_history_respects_free_chart_and_future_cutoff(insert):
    insert([make_record("free", 5, days_ago(0), ranking_type="top_free"),
            make_record("future", 1, date.today() + timedelta(days=10))])
    detail = TrendAnalyzer().get_game_details("free")["game"]
    history = RevenueHistoryEngine.get_game_revenue_history("free", days=7)
    assert history["timeline"][-1]["daily_revenue"] == detail["estimated_revenue_daily"]
    assert RevenueHistoryEngine.get_game_revenue_history("future")["timeline"] == []


def test_watchlist_preserves_selected_market(insert):
    insert([make_record("watch", 25, days_ago(1), country="vn"), make_record("watch", 1, days_ago(0), country="us")])
    db.add_to_watchlist("watch", "Watched", platform="mobile_appstore", country="vn")
    item = TrendAnalyzer().get_watchlist_dashboard_data()[0]
    assert item["country"] == "vn" and item["rank"] == 25


def calibration_point(platform="mobile_appstore", ranking_type="top_grossing", **changes):
    return {"game_title": "Known game", "platform": platform, "country": "us", "ranking_type": ranking_type,
            "rank": 5, "actual_monthly_revenue": 100000, "source": "https://example.com/earnings",
            "period_start": "2026-11-01", "period_end": "2026-11-30", **changes}


def test_calibration_separates_stores_charts_and_validation(temp_db):
    raw = RevenueEstimator.estimate_mobile_revenue(5, calibrated=False)["monthly_revenue"]
    calibration.add_point(calibration_point(actual_monthly_revenue=raw * 2))
    calibration.add_point(calibration_point(game_title="Independent validation game", actual_monthly_revenue=raw * 9, is_validation=True))
    assert calibration.get_factor("mobile_appstore", "us") == 2
    assert calibration.get_factor("mobile_googleplay", "us") == 1
    assert calibration.get_factor("mobile_appstore", "us", "top_free") == 1
    report = calibration.get_report()
    assert report["factors"][0]["points"] == 1
    assert report["validation"]["points"] == 1 and report["validation"]["mape_pct"] > 0
    with pytest.raises(ValueError):
        calibration.add_point(calibration_point(source=""))
    with pytest.raises(ValueError):
        calibration.add_point(calibration_point(is_validation=True))
    with pytest.raises(ValueError):
        calibration.add_point(calibration_point(actual_monthly_revenue=float("nan")))


def test_weekly_report_aggregates_seven_days_and_compares_common_charts(insert):
    for age, game in [(10, "old"), (0, "new")]:
        chart = [make_record(game, 1, days_ago(age)), make_record("stay", 2, days_ago(age))]
        insert(chart)
        record_chart_run(chart, "mobile_appstore", "us", "top_grossing", top_n=2)
    insert([make_record("stay", 4, days_ago(3)), make_record("discovery", 1, days_ago(0), platform="mobile_googleplay")])
    report = ReportGenerator().generate_market_report(period="weekly")
    assert report["coverage"] == {"current_days": 2, "previous_days": 1}
    assert {g["game_id"] for g in report["entered"]} == {"new"}
    assert {g["game_id"] for g in report["exited"]} == {"old"}
    assert "discovery" not in report["markdown"]


def test_research_keeps_chart_definitions_separate_and_requires_event_sources(insert):
    insert([make_record("g", 10, days_ago(0), country="vn"), make_record("g", 2, days_ago(0), country="us"),
            make_record("g", 1, days_ago(0), ranking_type="top_free")])
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        data = client.get("/api/research/game/g?platform=mobile_appstore&ranking_type=top_grossing").json()
        assert {s["country"] for s in data["series"]} == {"vn", "us"}
        assert {s["ranking_type"] for s in data["series"]} == {"top_grossing"}
        event = {"event_date": date.today().isoformat(), "event_type": "update", "title": "Patch", "source_url": "https://example.com/patch"}
        assert client.post("/api/research/game/g/events", json={**event, "source_url": "javascript:alert(1)"}).status_code == 422
        response = client.post("/api/research/game/g/events", json=event)
        assert response.status_code == 201
        assert client.get("/api/research/game/g").json()["events"][0]["title"] == "Patch"
        assert client.delete(f"/api/research/events/{response.json()['id']}").status_code == 200


def test_ai_separates_snapshot_evidence_from_design_hypotheses(monkeypatch):
    monkeypatch.setattr("app.analytics.gemini_client.resolve_gemini_key", lambda *a: "")
    analyst = AIAnalyst()
    result = analyst.analyze_game({**make_record("g", 5, days_ago(0)), "rank_source": "official_chart", "source_url": "https://example.com/chart"})
    assert result["evidence"][0]["classification"] == "observation"
    assert all(c["classification"] == "hypothesis" for c in result["claims"])
    assert all(c["context_evidence_ids"] == ["snapshot"] for c in result["claims"])


def test_liveops_does_not_invent_changelogs_or_revenue_lifts(temp_db, monkeypatch):
    from app.analytics.liveops_tracker import LiveOpsTracker
    tracker = LiveOpsTracker()
    monkeypatch.setattr(tracker, "fetch_liveops_info", lambda *a, **k: None)
    data = tracker.analyze_liveops("missing")
    assert data["event_timeline"] == [] and data["current_version"] == "N/A"
    assert data["revenue_impact"]["estimated_revenue_spike"] == "N/A"

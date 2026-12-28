from datetime import datetime, timedelta

from app.analytics.market_signals import MarketSignals
from app.database.db import log_crawl
from app.services.chart_sources import record_chart_run
from app.services.crawl_coverage import daily_coverage, expected_sources
from tests.conftest import make_record, days_ago


def test_sustained_breakout_detected(insert):
    recs = []
    for i, rank in enumerate([40, 35, 30, 22, 18]):
        recs.append(make_record("steady", rank, days_ago(4 - i)))
    for i, rank in enumerate([40, 40, 40, 40, 10]):
        recs.append(make_record("spike", rank, days_ago(4 - i)))
    for i, rank in enumerate([10, 30, 5, 25, 4]):
        recs.append(make_record("noisy", rank, days_ago(4 - i)))
    insert(recs)
    res = {r["game_id"]: r for r in MarketSignals.get_sustained_breakouts(window_days=7)}
    assert "steady" in res and res["steady"]["net_gain"] == 22
    assert res["steady"]["consistency_pct"] == 100.0
    assert res["spike"]["is_single_spike"] is True
    assert res["steady"]["momentum_score"] > res["spike"]["momentum_score"]
    assert "noisy" not in res  # only 50% of steps were non-drops


def test_breakout_needs_min_observations(insert):
    insert([make_record("two", 50, days_ago(1)), make_record("two", 10, days_ago(0))])
    assert MarketSignals.get_sustained_breakouts(window_days=7) == []


def test_weekly_row_is_not_a_daily_observation(insert, today):
    insert([make_record('climber', 40, days_ago(2)), make_record('climber', 30, days_ago(1)),
            dict(make_record('climber', 20, today), period_type='weekly')])
    assert not MarketSignals.get_sustained_breakouts(today=today)
    assert MarketSignals.get_genre_trends(today=today)['this_week']['snapshot_days'] == 2


def test_sustained_breakout_must_still_be_on_the_selected_chart(insert, today):
    insert([make_record("climber", rank, days_ago(3 - i)) for i, rank in enumerate([40, 30, 20])] + [
        make_record("other", 1, today), make_record("climber", 5, today, country="vn")])
    assert MarketSignals.get_sustained_breakouts(today=today) == []
    previous, = MarketSignals.get_sustained_breakouts(today=days_ago(1))
    assert previous["last_date"] == days_ago(1).isoformat()
    assert previous["current_rank"] == 20


def test_signals_api_uses_selected_end_date(insert, today):
    from fastapi.testclient import TestClient
    from app.main import app

    insert([make_record("climber", rank, days_ago(3 - i)) for i, rank in enumerate([40, 30, 20])])
    client = TestClient(app)  # No lifespan or scheduled crawl.
    url = "/api/signals/sustained-breakouts"
    assert client.get(url, params={"target_date": today}).json() == []
    selected = days_ago(1).isoformat()
    entry, = client.get(url, params={"target_date": selected}).json()
    assert entry["last_date"] == selected
    genres = client.get("/api/signals/genre-trends", params={"target_date": selected}).json()
    assert genres["this_week"]["end"] == selected


def test_partial_or_failed_run_cannot_drive_signals(insert, today):
    insert([make_record("climber", rank, days_ago(2 - i)) for i, rank in enumerate([40, 30, 20])])
    for result in ("success", "failed"):
        record_chart_run([{"rank": 20}], "mobile_appstore", "us", "top_grossing", 50, status=result)
        assert MarketSignals.get_sustained_breakouts(today=today) == []
        assert MarketSignals.get_genre_trends(today=today)["this_week"]["snapshot_days"] == 2


def test_genre_trends_week_over_week(insert):
    recs = []
    # previous week: Puzzle dominates; this week: RPG dominates
    for d in (8, 9):
        recs += [make_record("p1", 1, days_ago(d), genre="Puzzle"), make_record("r1", 9, days_ago(d), genre="RPG")]
    for d in (0, 1):
        recs += [make_record("p1", 9, days_ago(d), genre="Puzzle"), make_record("r1", 1, days_ago(d), genre="Role Playing, RPG")]
    insert(recs)
    t = MarketSignals.get_genre_trends()
    assert t["has_comparison"] is True
    g = {x["genre"]: x for x in t["genres"]}
    assert g["Puzzle"]["direction"] == "down"
    assert "Role Playing" in g and g["Role Playing"]["direction"] == "up"
    for x in t["genres"]:
        assert 0 <= x["share_pct"] <= 100


def test_no_genre_gain_or_loss_if_one_week_is_missing(insert):
    insert([make_record('puzzle', 1, days_ago(0))])
    trends = MarketSignals.get_genre_trends()
    assert not trends['has_comparison']
    assert not trends['rising'] and not trends['falling']
    assert trends['genres'][0]['delta_pp'] is None


def test_data_health_statuses(temp_db):
    log_crawl("pc_steam", "global", "most_played", 50, "success")
    log_crawl("mobile_appstore", "us", "top_free", 0, "failed", "Crawler returned 0 records")
    h = MarketSignals.get_data_health()
    st = {(s["platform"], s["ranking_type"]): s["status"] for s in h["sources"]}
    assert st[("pc_steam", "most_played")] == "ok"
    assert st[("mobile_appstore", "top_free")] == "failing"
    assert h["overall_status"] == "degraded"

    later = datetime.now() + timedelta(hours=48)
    h2 = MarketSignals.get_data_health(now=later)
    st2 = {(s["platform"], s["ranking_type"]): s["status"] for s in h2["sources"]}
    assert st2[("pc_steam", "most_played")] == "stale"


def test_health_uses_chart_coverage_even_when_transport_succeeded(temp_db):
    for platform, kind, n in (("mobile_appstore", "top_free", 50), ("mobile_googleplay", "search_free", 30)):
        record_chart_run([{"rank": 1}], platform, "vn", kind, n)
        log_crawl(platform, "vn", kind, 1, "success")
    health = MarketSignals.get_data_health()
    data = {s["ranking_type"]: s for s in health["sources"]}
    crawl = {s["ranking_type"]: s for s in daily_coverage(["vn"])["sources"]}
    assert data["top_free"]["status"] == crawl["top_free"]["status"] == "partial"
    assert data["top_free"]["last_success"] is None
    assert data["search_free"]["status"] == "ok" and crawl["search_free"]["status"] == "complete"
    assert health["overall_status"] == "degraded"
    assert health["sources_partial"] == 1 and health["sources_failing"] == 0

    record_chart_run([{"rank": i} for i in range(1, 51)], "mobile_appstore", "vn", "top_free", 50)
    repaired = MarketSignals.get_data_health()
    assert repaired["sources_ok"] == 2 and repaired["sources_partial"] == 0
    assert repaired["overall_status"] == "healthy"


def test_complete_chart_days_distinct_from_days_with_any_data(insert, today):
    insert([make_record("old", 1, days_ago(1)), make_record("new", 1, today)])
    charts = [s for s in expected_sources() if s["platform"] == "mobile_appstore" or s["ranking_type"] == "most_played"]
    for s in charts:
        record_chart_run([{"rank": i} for i in range(1, s["top_n"] + 1)],
                         s["platform"], s["country"], s["ranking_type"], s["top_n"])
    health = MarketSignals.get_data_health()
    assert health["days_with_data_30d"] == 2
    assert health["days_with_complete_charts_30d"] == 1
    assert health["daily_coverage"][-1]["complete_charts"] == len(charts) == health["expected_charts"]
    assert health["daily_coverage"][-2]["complete_charts"] == 0
    later = MarketSignals.get_data_health(now=datetime.now() + timedelta(days=10))
    assert later["sources_stale"] == len(charts)

from datetime import datetime, timedelta

from app.analytics.market_signals import MarketSignals
from app.database.db import log_crawl, get_db_connection
from app.services.chart_sources import record_chart_run
from app.services.crawl_coverage import daily_coverage, expected_sources
from app.data_quality import infer_rank_source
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


def _observed_chart(insert, today, platform, country, kind, count, top_n, source_name="crawler", **run_fields):
    observations = [dict(make_record(f"{platform}:{country}:{kind}:{rank}", rank, today,
                                    platform=platform, country=country, ranking_type=kind),
                         rank_source="external_chart" if kind.startswith("external_") else infer_rank_source(platform, kind))
                    for rank in range(1, count + 1)]
    insert(observations)
    record_chart_run(observations, platform, country, kind, top_n,
                     source_name=source_name, snapshot_date=today.isoformat(), **run_fields)
    return observations


def test_data_health_statuses(temp_db):
    log_crawl("pc_steam", "global", "most_played", 50, "success")
    log_crawl("mobile_appstore", "us", "top_free", 0, "failed", "Crawler returned 0 records")
    health = MarketSignals.get_data_health()
    sources = {(s["platform"], s["country"], s["ranking_type"]): s for s in health["sources"]}
    steam = sources[("pc_steam", "global", "most_played")]
    assert steam["status"] == "unverified" and steam["last_success"] is None
    assert steam["last_items_count"] == 50
    assert sources[("mobile_appstore", "us", "top_free")]["status"] == "failing"
    assert health["sources_unverified"] == 1
    assert health["sources_missing"] == health["expected_sources"] - 2
    assert health["overall_status"] == "down"

    later = MarketSignals.get_data_health(now=datetime.now() + timedelta(hours=48))
    assert next(s for s in later["sources"] if s["platform"] == "pc_steam" and s["ranking_type"] == "most_played")["status"] == "unverified"


def test_health_uses_chart_coverage_even_when_transport_succeeded(insert, today):
    for platform, kind, n in (("mobile_appstore", "top_free", 50), ("mobile_googleplay", "search_free", 30)):
        _observed_chart(insert, today, platform, "vn", kind, 1, n)
        log_crawl(platform, "vn", kind, 1, "success")
    health = MarketSignals.get_data_health()
    data = {s["ranking_type"]: s for s in health["sources"] if s["country"] == "vn"}
    crawl = {s["ranking_type"]: s for s in daily_coverage(["vn"])["sources"]}
    assert data["top_free"]["status"] == crawl["top_free"]["status"] == "partial"
    assert data["top_free"]["last_success"] is None
    assert data["search_free"]["status"] == "ok" and crawl["search_free"]["status"] == "complete"
    assert data["search_free"]["source_kind"] == "sample"
    assert health["overall_status"] == "degraded"
    assert health["sources_partial"] == 1 and health["sources_failing"] == 0

    _observed_chart(insert, today, "mobile_appstore", "vn", "top_free", 50, 50)
    repaired = MarketSignals.get_data_health()
    assert repaired["sources_ok"] == 2 and repaired["sources_partial"] == 0
    assert repaired["sources_missing"] == repaired["expected_sources"] - 2
    assert repaired["overall_status"] == "degraded"  # Other configured sources still have no attempt.


def test_complete_chart_days_distinct_from_days_with_any_data(insert, today):
    insert([make_record("old", 1, days_ago(1))])
    charts = [s for s in expected_sources() if s["platform"] == "mobile_appstore" or s["ranking_type"] == "most_played"]
    for spec in charts:
        _observed_chart(insert, today, spec["platform"], spec["country"], spec["ranking_type"], spec["top_n"], spec["top_n"])
    health = MarketSignals.get_data_health()
    assert health["days_with_data_30d"] == 2
    assert health["days_with_complete_charts_30d"] == 1
    assert health["daily_coverage"][-1]["complete_charts"] == len(charts) == health["expected_charts"]
    assert health["daily_coverage"][-2]["complete_charts"] == 0
    assert health["daily_coverage"][-2]["unverified_charts"] == 1
    assert health["coverage_audit"]["ranked_chart_days"]["unverified"] == 1
    later = MarketSignals.get_data_health(now=datetime.now() + timedelta(days=10))
    assert later["sources_stale"] == len(charts)


def test_empty_database_stays_no_data_and_lists_every_expected_source(temp_db):
    health = MarketSignals.get_data_health()
    assert health["overall_status"] == "no_data"
    assert health["sources_missing"] == health["expected_sources"] == len(expected_sources())
    assert health["days_with_data_30d"] == 0
    assert health["days_with_complete_charts_30d"] == 0
    assert health["coverage_audit"]["ranked_chart_days"]["missing"] == health["expected_charts"] * 30
    assert all(source["configured"] and source["last_attempt"] is None for source in health["sources"])


def test_snapshot_only_chart_is_unverified_but_not_never_attempted(insert, today):
    insert([make_record("legacy", 1, today)])
    health = MarketSignals.get_data_health()
    source = next(s for s in health["sources"] if s["platform"] == "mobile_appstore" and s["country"] == "us" and s["ranking_type"] == "top_grossing")
    assert source["status"] == "unverified" and source["coverage_reason"] == "unverified_completeness"
    assert health["sources_unverified"] == 1
    assert health["sources_missing"] == health["expected_sources"] - 1
    assert health["overall_status"] == "down"


def test_legacy_discovery_log_is_not_mislabeled_as_incomplete_ranked_chart(temp_db):
    log_crawl("mobile_googleplay", "vn", "search_free", 3, "success")
    health = MarketSignals.get_data_health()
    source = next(s for s in health["sources"] if s["country"] == "vn" and s["ranking_type"] == "search_free")
    assert source["source_kind"] == "sample" and source["status"] == "ok"
    assert source["coverage_reason"] == "legacy_sample_observed"
    assert health["sources_unverified"] == health["sources_partial"] == 0
    later = MarketSignals.get_data_health(now=datetime.now() + timedelta(hours=48))
    assert later["sources_stale"] == 1


def test_manifest_without_matching_snapshot_cannot_mark_source_healthy(temp_db):
    record_chart_run([{"rank": rank, "game_id": str(rank), "rank_source": "official_chart"}
                      for rank in range(1, 51)], "mobile_appstore", "us", "top_free", 50)
    health = MarketSignals.get_data_health()
    assert health["sources_ok"] == 0 and health["sources_partial"] == 1
    assert health["days_with_complete_charts_30d"] == 0
    source = next(s for s in health["sources"] if s["country"] == "us" and s["ranking_type"] == "top_free")
    assert source["coverage_reason"] == "snapshot_mismatch"


def test_healthy_requires_all_configured_sources_and_retired_failure_is_context(insert, today):
    for spec in expected_sources():
        _observed_chart(insert, today, spec["platform"], spec["country"], spec["ranking_type"], spec["top_n"], spec["top_n"])
    log_crawl("mobile_googleplay", "global", "top_free", 0, "failed", "Retired search configuration")
    health = MarketSignals.get_data_health()
    assert health["overall_status"] == "healthy"
    assert health["sources_ok"] == health["expected_sources"]
    assert health["sources_failing"] == health["sources_missing"] == 0
    context = next(s for s in health["sources"] if s["platform"] == "mobile_googleplay" and s["country"] == "global")
    assert context["configured"] is False and context["status"] == "failing"


def test_later_transport_failure_does_not_hide_behind_older_complete_manifest(insert, today):
    _observed_chart(insert, today, "mobile_appstore", "us", "top_free", 50, 50)
    initial = datetime.now().replace(microsecond=0) - timedelta(hours=1)
    conn = get_db_connection()
    try:
        conn.execute("UPDATE chart_runs SET collected_at=?", (initial.isoformat(),))
        conn.execute("INSERT INTO crawl_history(crawled_at,platform,country,ranking_type,items_count,status,error_message) VALUES (?,?,?,?,?,?,?)",
                     ((initial + timedelta(minutes=5)).isoformat(sep=" "), "mobile_appstore", "us", "top_free", 0, "failed", "New attempt failed"))
        conn.commit()
    finally:
        conn.close()
    health = MarketSignals.get_data_health()
    source = next(s for s in health["sources"] if s["country"] == "us" and s["ranking_type"] == "top_free")
    assert source["status"] == "failing" and source["last_error"] == "New attempt failed"
    assert source["last_success"] == initial.isoformat()


def test_manual_import_context_cannot_fulfill_unattempted_automatic_feed(insert, today, monkeypatch):
    from app.analytics import market_signals
    from app.services import crawl_coverage

    feed = {"platform": "mobile_googleplay", "country": "vn", "ranking_type": "external_top_free",
            "top_n": 2, "source_name": "android_feed", "config_hash": "current-feed",
            "key": "mobile_googleplay:vn:external_top_free"}
    monkeypatch.setattr(market_signals, "expected_sources", lambda: [feed])
    monkeypatch.setattr(crawl_coverage, "expected_sources", lambda countries=None: [feed])
    _observed_chart(insert, today, "mobile_googleplay", "vn", "external_top_free", 2, 2, source_name="android_csv")
    health = MarketSignals.get_data_health()
    sources = {source["source_name"]: source for source in health["sources"]}
    assert sources["android_feed"]["configured"] and sources["android_feed"]["status"] == "missing"
    assert not sources["android_csv"]["configured"] and sources["android_csv"]["status"] == "ok"
    assert health["sources_missing"] == health["expected_sources"] == 1
    assert health["sources_ok"] == 0 and health["overall_status"] == "down"

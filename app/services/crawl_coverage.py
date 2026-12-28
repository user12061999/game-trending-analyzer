"""Expected daily sources and completeness, including sources never attempted."""

from datetime import date

from app.config import DEFAULT_CRAWL_COUNTRIES
from app.database.db import get_db_connection

SAMPLE_TYPES = ("search_free", "search_grossing", "activity")


def chart_run_status(source, row):
    """A non-empty discovery sample is collected even if it has fewer than N rows."""
    if not row or (source.get("config_hash") and source["config_hash"] != row["config_hash"]):
        return "missing"
    if row["status"] != "success":
        return "failed"
    if row["items_count"] <= 0 or row["top_n"] != source["top_n"]:
        return "partial"
    if row["is_complete"] or source["ranking_type"] in SAMPLE_TYPES:
        return "complete"
    return "partial"


def expected_sources(countries=None):
    requested_countries = countries
    countries = sorted({c.lower() for c in (countries if countries is not None else DEFAULT_CRAWL_COUNTRIES)} - {"global"})
    sources = [
        {"platform": "pc_steam", "country": "global", "ranking_type": "most_played", "top_n": 50},
        {"platform": "pc_steam", "country": "global", "ranking_type": "activity", "top_n": 50},
    ]
    for country in countries:
        for platform, types, limit in (("mobile_appstore", ("top_free", "top_grossing"), 50),
                                       ("mobile_googleplay", ("search_free", "search_grossing"), 30)):
            sources.extend({"platform": platform, "country": country, "ranking_type": kind, "top_n": limit} for kind in types)
    from app.services.android_source import source_settings, source_fingerprint
    feed = source_settings()
    if feed["enabled"]:
        feed_countries = feed["countries"] if requested_countries is None else set(feed["countries"]) & set(countries)
        for country in sorted(feed_countries):
            sources.extend({"platform": "mobile_googleplay", "country": country, "ranking_type": "external_" + kind,
                            "top_n": feed["top_n"], "source_name": "android_feed", "config_hash": source_fingerprint(feed)} for kind in feed["ranking_types"])
    for source in sources:
        source.setdefault("source_name", "crawler")
        source["key"] = ":".join(source[k] for k in ("platform", "country", "ranking_type"))
    return sources


def daily_coverage(countries=None, target_date=None):
    day = (target_date or date.today()).isoformat()
    sources = expected_sources(countries)
    conn = get_db_connection()
    try:
        for source in sources:
            row = conn.execute("""SELECT * FROM chart_runs WHERE platform=? AND country=? AND ranking_type=?
                AND snapshot_date=? AND source_name=? ORDER BY collected_at DESC,id DESC LIMIT 1""",
                (source["platform"], source["country"], source["ranking_type"], day, source["source_name"])).fetchone()
            source.update(status=chart_run_status(source, row), items_count=row["items_count"] if row else 0,
                          last_attempt=row["collected_at"] if row else None,
                          error=row["error_message"] if row else None)
    finally:
        conn.close()
    complete = sum(s["status"] == "complete" for s in sources)
    return {"date": day, "expected": len(sources), "complete": complete, "pending": len(sources) - complete,
            "sources": sources, "all_complete": complete == len(sources)}

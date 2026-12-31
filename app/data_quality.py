"""Shared provenance rules for snapshots and all downstream analytics."""

OFFICIAL_RANK_SQL = "rank_source IN ('official_chart', 'external_chart')"
SEARCH_TYPES = {"top_free": "search_free", "top_grossing": "search_grossing", "trending": "search_trending"}


def infer_rank_source(platform, ranking_type):
    if platform == "mobile_googleplay":
        return "search_results"
    if platform == "pc_steam" and ranking_type in ("top_sellers", "activity"):
        return "activity_sample"
    if platform == "mobile_appstore" or (platform == "pc_steam" and ranking_type == "most_played"):
        return "official_chart"
    return "unknown"


def snapshot_with_sources(record):
    """Add metadata for new/imported records without inventing measurements."""
    rec = dict(record)
    rec.setdefault("rank_source", infer_rank_source(rec.get("platform"), rec.get("ranking_type")))
    rec.setdefault("score_source", "observed" if rec.get("score") is not None else "unavailable")
    rec.setdefault("installs_source", "unknown")
    rec.setdefault("source_url", rec.get("store_url") or "")
    rec.setdefault("source_country", "us" if rec.get("platform") == "mobile_googleplay" and rec.get("country") == "global" else rec.get("country", ""))
    rec.setdefault("source_query", "")
    return rec


def public_snapshot(record):
    rec = snapshot_with_sources(record)
    if rec["score_source"] not in ("observed", "itunes_lookup", "steamspy_reviews"):
        rec["score"] = None
    if rec.get("platform") == "mobile_googleplay" and rec["installs_source"] != "store_reported":
        rec["estimated_downloads"] = None
    rec["is_official_chart"] = rec["rank_source"] == "official_chart"
    rec["rank_label"] = {
        "official_chart": "Thứ hạng bảng xếp hạng",
        "search_results": "Vị trí trong kết quả tìm kiếm",
        "activity_sample": "Vị trí trong mẫu hoạt động SteamSpy",
        "external_chart": "BXH từ nguồn do người dùng khai báo",
    }.get(rec["rank_source"], "Vị trí chưa xác minh")
    return rec


def can_estimate(record):
    chart_scope = record.get("ranking_type", "")
    ranking_type = chart_scope.removeprefix("external_")
    if record.get("rank_source") == "external_chart":
        from app.analytics.calibration import get_calibration_status
        return (ranking_type in ("top_free", "top_grossing") and
                get_calibration_status(record.get("platform"), record.get("country"), chart_scope) == "calibrated")
    return record.get("rank_source") == "official_chart" and ranking_type in (
        "top_grossing", "top_free", "most_played",
    )

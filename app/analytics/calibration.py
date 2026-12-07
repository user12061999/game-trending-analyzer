"""Revenue model calibration from known (real) revenue figures.

The user records games whose real monthly revenue is known (earnings reports,
publisher statements, etc.) together with the chart rank at that time. For each
(store, country, chart type) the model's estimate is compared with the real figure and the
median ratio becomes a multiplier applied to all future estimates.
"""

import statistics
import math
import threading
from datetime import date, datetime
from urllib.parse import urlparse
from typing import Any, Dict, List, Optional, Tuple

from app import config
from app.database.db import get_db_connection

# Safety bounds so a single bad data point can't blow up every estimate
MIN_FACTOR = 0.1
MAX_FACTOR = 10.0
# Points needed before a country-specific factor is trusted; otherwise fall back to the platform-wide factor
MIN_POINTS_PER_COUNTRY = 1
MIN_POINTS_PLATFORM_WIDE = 2

_cache_lock = threading.Lock()
_cache: Dict[str, Any] = {"db": None, "factors": None}


def _clamp(v: float) -> float:
    return max(MIN_FACTOR, min(MAX_FACTOR, v))


def invalidate_cache() -> None:
    with _cache_lock:
        _cache["db"] = None
        _cache["factors"] = None


def _model_monthly(point: Dict[str, Any]) -> int:
    """Uncalibrated model estimate (monthly) for a calibration point."""
    from app.analytics.revenue_estimator import RevenueEstimator
    if point["platform"] in ("pc", "pc_steam"):
        est = RevenueEstimator.estimate_pc_revenue(
            point.get("price") or "", "", point.get("player_count") or 0, point["rank"], calibrated=False
        )
    else:
        est = RevenueEstimator.estimate_mobile_revenue(
            point["rank"], country=point["country"], ranking_type=point.get("ranking_type") or "top_grossing",
            calibrated=False,
        )
    period_days = 30
    if point.get("period_start") and point.get("period_end"):
        period_days = (date.fromisoformat(point["period_end"]) - date.fromisoformat(point["period_start"])).days + 1
    return est["daily_revenue"] * period_days


def list_points() -> List[Dict[str, Any]]:
    conn = get_db_connection()
    try:
        rows = conn.execute("SELECT * FROM revenue_calibration ORDER BY created_at DESC, id DESC").fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        conn.close()


def add_point(data: Dict[str, Any]) -> Dict[str, Any]:
    platform = (data.get("platform") or "mobile").lower()
    if platform not in ("mobile", "pc", "mobile_appstore", "mobile_googleplay", "pc_steam"):
        raise ValueError("Chọn iOS App Store, Android Google Play hoặc PC Steam")
    rank = int(data.get("rank") or 0)
    actual = float(data.get("actual_monthly_revenue") or 0)
    title = (data.get("game_title") or "").strip()
    if rank < 1 or not math.isfinite(actual) or actual <= 0 or not title:
        raise ValueError("Cần game_title, rank >= 1 và actual_monthly_revenue > 0")
    country = (data.get("country") or ("global" if platform in ("pc", "pc_steam") else "us")).lower()
    ranking_type = data.get("ranking_type") or ("most_played" if platform == "pc_steam" else "top_grossing")
    if ranking_type not in ("top_free", "top_grossing", "most_played"):
        raise ValueError("Không hiệu chỉnh từ vị trí tìm kiếm hoặc mẫu hoạt động")
    start, end = data.get("period_start"), data.get("period_end")
    source = (data.get("source") or "").strip()
    if platform not in ("mobile", "pc"):
        parsed = urlparse(source)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or not start or not end:
            raise ValueError("Cần URL nguồn doanh thu và ngày bắt đầu/kết thúc kỳ đo")
    if bool(start) != bool(end):
        raise ValueError("Cần cả ngày bắt đầu và ngày kết thúc")
    if start and not 1 <= (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 <= 366:
        raise ValueError("Kỳ đo phải dài từ 1 đến 366 ngày")
    validation = str(data.get("is_validation", "0")).lower() in ("1", "true", "on")
    if platform == "pc_steam" and (country != "global" or ranking_type != "most_played"):
        raise ValueError("Steam CCU dùng thị trường global và bảng most_played")
    if platform in ("mobile_appstore", "mobile_googleplay") and (country == "global" or ranking_type == "most_played"):
        raise ValueError("Mobile cần quốc gia cụ thể và bảng Top Free/Top Grossing có nguồn xác minh")
    conn = get_db_connection()
    try:
        if start and conn.execute("""SELECT 1 FROM revenue_calibration WHERE game_title = ? AND platform = ?
            AND country = ? AND ranking_type = ? AND period_start = ? AND period_end = ? AND is_validation != ?""",
            (title, platform, country, ranking_type, start, end, int(validation))).fetchone():
            raise ValueError("Không dùng cùng game và kỳ đo cho cả hiệu chỉnh và kiểm định")
        cur = conn.execute("""
            INSERT INTO revenue_calibration
                (game_title, platform, country, ranking_type, rank, player_count, price,
                 actual_monthly_revenue, source, created_at, period_start, period_end, is_validation)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            title, platform, country, ranking_type, rank,
            int(data.get("player_count") or 0), data.get("price") or "",
            actual, source, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), start, end, int(validation),
        ))
        conn.commit()
        new_id = cur.lastrowid
    finally:
        conn.close()
    invalidate_cache()
    return {"id": new_id}


def delete_point(point_id: int) -> bool:
    conn = get_db_connection()
    try:
        cur = conn.execute("DELETE FROM revenue_calibration WHERE id = ?", (point_id,))
        conn.commit()
        deleted = cur.rowcount > 0
    finally:
        conn.close()
    invalidate_cache()
    return deleted


def _compute_factors(points: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_key: Dict[Tuple[str, str, str], List[float]] = {}
    by_platform: Dict[Tuple[str, str], List[float]] = {}
    for p in points:
        if p.get("is_validation"):
            continue
        model = _model_monthly(p)
        if model <= 0:
            continue
        ratio = p["actual_monthly_revenue"] / model
        rtype = p.get("ranking_type") or "top_grossing"
        by_key.setdefault((p["platform"], p["country"], rtype), []).append(ratio)
        by_platform.setdefault((p["platform"], rtype), []).append(ratio)
    return {
        "country": {k: _clamp(statistics.median(v)) for k, v in by_key.items() if len(v) >= MIN_POINTS_PER_COUNTRY},
        "platform": {k: _clamp(statistics.median(v)) for k, v in by_platform.items() if len(v) >= MIN_POINTS_PLATFORM_WIDE},
        "counts": {k: len(v) for k, v in by_key.items()},
    }


def _factors() -> Dict[str, Any]:
    db = str(config.DB_PATH)
    with _cache_lock:
        if _cache["db"] == db and _cache["factors"] is not None:
            return _cache["factors"]
    factors = _compute_factors(list_points())
    with _cache_lock:
        _cache["db"] = db
        _cache["factors"] = factors
    return factors


def get_factor(platform: str, country: Optional[str], ranking_type: str = "top_grossing") -> float:
    """Multiplier for (platform, country); 1.0 when there is no calibration data."""
    f = _factors()
    country = (country or "").lower()
    if (platform, country, ranking_type) in f["country"]:
        return f["country"][(platform, country, ranking_type)]
    return f["platform"].get((platform, ranking_type), 1.0)


def get_calibration_status(platform, country, ranking_type="top_grossing"):
    factors = _factors()
    count = factors["counts"].get((platform, country, ranking_type), 0)
    if count:
        return "calibrated" if count >= 3 else "limited_calibration"
    return "platform_fallback" if (platform, ranking_type) in factors["platform"] else "uncalibrated"


def get_report() -> Dict[str, Any]:
    """All points with model vs actual error, plus the factors currently in effect."""
    points = list_points()
    f = _factors()
    rows = []
    for p in points:
        raw = _model_monthly(p)
        factor = get_factor(p["platform"], p["country"], p.get("ranking_type") or "top_grossing")
        calibrated = int(raw * factor)
        actual = p["actual_monthly_revenue"]
        rows.append({
            **p,
            "model_monthly_raw": raw,
            "model_monthly_calibrated": calibrated,
            "raw_error_pct": round((raw - actual) / actual * 100, 1) if actual else None,
            "calibrated_error_pct": round((calibrated - actual) / actual * 100, 1) if actual else None,
            "evaluation_role": "validation" if p.get("is_validation") else "training",
        })
    return {
        "points": rows,
        "factors": [
            {"platform": k[0], "country": k[1], "ranking_type": k[2], "factor": round(v, 3), "points": f["counts"].get(k, 0)}
            for k, v in sorted(f["country"].items())
        ],
        "platform_factors": {f"{k[0]}:{k[1]}": round(v, 3) for k, v in f["platform"].items()},
        "validation": {
            "points": sum(r["evaluation_role"] == "validation" for r in rows),
            "mape_pct": round(statistics.mean(abs(r["calibrated_error_pct"]) for r in rows if r["evaluation_role"] == "validation"), 1) if any(r["evaluation_role"] == "validation" for r in rows) else None,
            "note": "Sai số chỉ tính trên tập kiểm định riêng, không dùng các điểm đã hiệu chỉnh.",
        },
        "bounds": [MIN_FACTOR, MAX_FACTOR],
    }

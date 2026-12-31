"""Revenue model calibration from known (real) revenue figures.

The user records games whose real monthly revenue is known (earnings reports,
publisher statements, etc.) together with the chart rank at that time. For each
(store, country, chart type) the model's estimate is compared with the real figure and the
median ratio becomes a multiplier applied to all future estimates.
"""

import statistics
import math
import threading
import csv
import hashlib
import io
import json
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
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
MIN_TRAINING_GAMES = 3
TARGET_TRAINING_GAMES = 5
MAX_IMPORT_ROWS = 100
MAX_CSV_CHARS = 250000
EXACT_PLATFORMS = ("mobile_appstore", "mobile_googleplay", "pc_steam")
CSV_COLUMNS = ("game_title", "platform", "country", "ranking_type", "rank",
               "actual_monthly_revenue", "currency", "period_start", "period_end",
               "source", "is_validation", "player_count", "price")
_POINT_COLUMNS = ("game_title", "platform", "country", "ranking_type", "rank",
                  "player_count", "price", "actual_monthly_revenue", "source",
                  "period_start", "period_end", "is_validation")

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
            point["rank"], country=point["country"], ranking_type=(point.get("ranking_type") or "top_grossing").removeprefix("external_"),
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


def _integer(value, name, minimum=0):
    try:
        parsed = Decimal(str(value))
        if not parsed.is_finite() or parsed != parsed.to_integral_value() or not minimum <= parsed <= 1000000000:
            raise ValueError()
        return int(parsed)
    except (ValueError, InvalidOperation):
        raise ValueError(f"{name} phải là số nguyên từ {minimum} đến 1000000000") from None


def _scope(data):
    platform = str(data.get("platform") or "").strip().lower()
    country = str(data.get("country") or "").strip().lower()
    ranking_type = str(data.get("ranking_type") or "").strip().lower()
    if platform not in EXACT_PLATFORMS:
        raise ValueError("Cần cửa hàng cụ thể: mobile_appstore, mobile_googleplay hoặc pc_steam")
    if country not in {c["code"] for c in config.SUPPORTED_COUNTRIES}:
        raise ValueError("Quốc gia không được hỗ trợ")
    allowed = {"most_played"} if platform == "pc_steam" else {"top_free", "top_grossing"}
    if platform == "mobile_googleplay":
        allowed |= {"external_top_free", "external_top_grossing"}
    if ranking_type not in allowed:
        raise ValueError("Loại bảng không khớp cửa hàng; không dùng thứ hạng tìm kiếm để hiệu chỉnh")
    if (platform == "pc_steam") != (country == "global"):
        raise ValueError("Steam dùng global; mobile cần quốc gia cụ thể khớp nguồn doanh thu")
    return {"platform": platform, "country": country, "ranking_type": ranking_type}


def _normalize_point(data, strict=False):
    platform = str(data.get("platform") or "mobile").strip().lower()
    if platform not in ("mobile", "pc", "mobile_appstore", "mobile_googleplay", "pc_steam"):
        raise ValueError("Chọn iOS App Store, Android Google Play hoặc PC Steam")
    rank = _integer(data.get("rank") or 0, "rank", 1)
    if isinstance(data.get("actual_monthly_revenue"), bool):
        raise ValueError("Doanh thu phải là một số USD dương, hữu hạn")
    actual = float(data.get("actual_monthly_revenue") or 0)
    title = " ".join(str(data.get("game_title") or "").split())
    if not math.isfinite(actual) or actual <= 0 or actual > 1e15 or not title or len(title) > 200:
        raise ValueError("Cần game_title, rank >= 1 và actual_monthly_revenue > 0")
    country = str(data.get("country") or ("global" if platform in ("pc", "pc_steam") else "us")).strip().lower()
    ranking_type = str(data.get("ranking_type") or ("most_played" if platform == "pc_steam" else "top_grossing")).strip().lower()
    if ranking_type not in ("top_free", "top_grossing", "most_played", "external_top_free", "external_top_grossing"):
        raise ValueError("Không hiệu chỉnh từ vị trí tìm kiếm hoặc mẫu hoạt động")
    start, end = data.get("period_start") or None, data.get("period_end") or None
    source = str(data.get("source") or "").strip()
    if platform not in ("mobile", "pc") or strict:
        scope = _scope({"platform": platform, "country": country, "ranking_type": ranking_type})
        platform, country, ranking_type = scope["platform"], scope["country"], scope["ranking_type"]
        parsed = urlparse(source)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password
                or any(c.isspace() for c in source) or len(source) > 2000 or not start or not end):
            raise ValueError("Cần URL nguồn doanh thu và ngày bắt đầu/kết thúc kỳ đo")
    if strict and str(data.get("currency") or "").strip().upper() != "USD":
        raise ValueError("currency phải là USD; chỉ nhập doanh thu USD khớp phạm vi nguồn")
    if bool(start) != bool(end):
        raise ValueError("Cần cả ngày bắt đầu và ngày kết thúc")
    if start:
        try:
            start_day, end_day = date.fromisoformat(start), date.fromisoformat(end)
        except (ValueError, TypeError):
            raise ValueError("Ngày đo phải có dạng YYYY-MM-DD") from None
        if start != start_day.isoformat() or end != end_day.isoformat():
            raise ValueError("Ngày đo phải có dạng YYYY-MM-DD")
        if not 1 <= (end_day - start_day).days + 1 <= 366 or end_day > date.today():
            raise ValueError("Kỳ đo phải dài 1–366 ngày và đã kết thúc, không dùng doanh thu tương lai")
    validation_value = str(data.get("is_validation", "0")).strip().lower()
    if validation_value not in ("", "0", "false", "off", "1", "true", "on"):
        raise ValueError("is_validation phải là 0 hoặc 1")
    validation = validation_value in ("1", "true", "on")
    return dict(game_title=title, platform=platform, country=country, ranking_type=ranking_type, rank=rank,
                player_count=_integer(data.get("player_count") or 0, "player_count"),
                price=str(data.get("price") or "").strip()[:100], actual_monthly_revenue=actual,
                source=source, period_start=start, period_end=end, is_validation=int(validation))


def _game_key(point):
    return unicodedata.normalize("NFKC", " ".join(point["game_title"].split())).casefold()


def _conflict(point, existing):
    for other in existing:
        if (_game_key(other) != _game_key(point) or other["platform"] != point["platform"]
                or (other.get("ranking_type") or "top_grossing") != point["ranking_type"]):
            continue
        # Country fallback factors can reuse observations from another country.
        if bool(other.get("is_validation")) != bool(point["is_validation"]):
            return "Một game trong cùng cửa hàng/loại bảng chỉ thuộc một tập hiệu chỉnh hoặc kiểm định, kể cả khác kỳ/quốc gia"
        if other["country"] != point["country"]:
            continue
        if not all((point.get("period_start"), point.get("period_end"), other.get("period_start"), other.get("period_end"))):
            return "Game đã có điểm không ghi kỳ đo; cần kiểm tra/xóa điểm cũ trước khi thêm"
        if max(point["period_start"], other["period_start"]) <= min(point["period_end"], other["period_end"]):
            return "Trùng hoặc chồng lấn kỳ doanh thu của cùng game/cửa hàng/quốc gia/loại bảng"
    return None


def _insert_point(conn, point):
    columns = (*_POINT_COLUMNS, "created_at")
    cur = conn.execute(f"INSERT INTO revenue_calibration ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                       (*[point[key] for key in _POINT_COLUMNS], datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    return cur.lastrowid


def add_point(data: Dict[str, Any]) -> Dict[str, Any]:
    point = _normalize_point(data)
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = [dict(row) for row in conn.execute("SELECT * FROM revenue_calibration")]
        conflict = _conflict(point, existing)
        if conflict:
            raise ValueError(conflict)
        new_id = _insert_point(conn, point)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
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


def csv_template():
    """Header only: example amounts would not be real calibration observations."""
    stream = io.StringIO(newline="")
    csv.writer(stream).writerow(CSV_COLUMNS)
    return stream.getvalue()


def _eligible_points(points):
    eligible = []
    for point in points:
        if point.get("platform") not in EXACT_PLATFORMS:
            continue
        try:
            eligible.append({**point, **_normalize_point(point)})
        except (ValueError, TypeError):
            continue
    # Old databases may predate admission checks. Conflicting observations do not
    # become readiness evidence just because they were already stored.
    return [point for index, point in enumerate(eligible)
            if not _conflict(point, eligible[:index] + eligible[index + 1:])]


def scoped_readiness(scope, points=None):
    scope = _scope(scope)
    available = _eligible_points(list_points() if points is None else points)
    selected = [point for point in available if all(point[key] == value for key, value in scope.items())]
    training = [p for p in selected if not p["is_validation"]]
    validation = [p for p in selected if p["is_validation"]]
    training_games = len({_game_key(point) for point in training})
    validation_games = len({_game_key(point) for point in validation})
    if training_games < MIN_TRAINING_GAMES:
        status = "needs_training_data"
    elif not validation_games:
        status = "needs_validation_data"
    else:
        status = "ready_for_review"
    return {**scope, "status": status, "training_games": training_games, "validation_games": validation_games,
            "training_points": len(training), "validation_points": len(validation),
            "minimum_training_games": MIN_TRAINING_GAMES, "target_training_games": TARGET_TRAINING_GAMES,
            "missing_training_games": max(0, MIN_TRAINING_GAMES - training_games),
            "note": "Cần 3–5 game có doanh thu thật khớp cửa hàng/quốc gia/loại bảng và game kiểm định riêng. Đủ mẫu chỉ có nghĩa là có thể xem xét sai số, chưa chứng minh dự báo chính xác."}


def dataset_readiness(points):
    keys = sorted({(p["platform"], p["country"], p.get("ranking_type") or "top_grossing")
                   for p in points if p.get("platform") in EXACT_PLATFORMS})
    scopes = []
    for platform, country, ranking_type in keys:
        try:
            scopes.append(scoped_readiness(dict(platform=platform, country=country, ranking_type=ranking_type), points))
        except ValueError:
            continue
    return {"scopes": scopes, "minimum_training_games": MIN_TRAINING_GAMES,
            "target_training_games": TARGET_TRAINING_GAMES,
            "ineligible_points": len(points) - len(_eligible_points(points)),
            "note": "Chỉ tính game có cửa hàng, quốc gia, kỳ đã kết thúc và URL nguồn rõ ràng. Điểm cũ thiếu phạm vi hoặc trùng/chồng lấn không được tính là bộ dữ liệu sẵn sàng."}


def _csv_preview(csv_text, scope, existing):
    scope = _scope(scope)
    if not isinstance(csv_text, str) or not csv_text.strip() or len(csv_text) > MAX_CSV_CHARS:
        raise ValueError(f"CSV phải có nội dung và không vượt quá {MAX_CSV_CHARS} ký tự")
    rows, errors, accepted = [], [], []
    try:
        reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")), strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)):
            raise ValueError("CSV có tên cột bị lặp")
        required = set(CSV_COLUMNS) - {"player_count", "price"}
        if required - set(headers) or set(headers) - set(CSV_COLUMNS):
            raise ValueError("Tên cột CSV không đúng mẫu; hãy tải mẫu CSV trống")
        for raw in reader:
            if len(rows) >= MAX_IMPORT_ROWS:
                raise ValueError(f"Mỗi lần chỉ nhập tối đa {MAX_IMPORT_ROWS} dòng")
            row_number, point, error = reader.line_num, None, None
            try:
                if None in raw or any(value is None for value in raw.values()):
                    raise ValueError("Số ô không khớp số cột CSV")
                point = _normalize_point({key: value.strip() for key, value in raw.items()}, strict=True)
                if any(point[key] != value for key, value in scope.items()):
                    raise ValueError("Phạm vi dòng không khớp cửa hàng/quốc gia/loại bảng đã chọn")
                conflict = _conflict(point, existing + accepted)
                if conflict:
                    raise ValueError(conflict)
                accepted.append(point)
            except (ValueError, TypeError) as exc:
                error = str(exc)
                errors.append({"row_number": row_number, "message": error})
            rows.append({"row_number": row_number, "point": point, "error": error})
    except csv.Error as exc:
        raise ValueError("CSV không hợp lệ; kiểm tra dấu ngoặc kép và số cột") from exc
    if not rows:
        errors.append({"row_number": None, "message": "CSV mới có tiêu đề; hãy điền số liệu thật trước khi xem trước"})
    valid = not errors
    token = hashlib.sha256(json.dumps({"csv": csv_text, "scope": scope,
        "existing": sorted(existing, key=lambda point: point["id"])}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"valid": valid, "scope": scope, "rows": rows, "errors": errors, "row_count": len(rows),
            "preview_token": token if valid else None,
            "current_readiness": scoped_readiness(scope, existing),
            "proposed_readiness": scoped_readiness(scope, existing + accepted) if valid else None,
            "message": "Xem trước không lưu dữ liệu. Cần xác nhận nguồn đo đúng phạm vi trước khi nhập."}


def preview_csv(csv_text, scope):
    return _csv_preview(csv_text, scope, list_points())


def import_csv(csv_text, scope, preview_token, confirmed=False):
    if confirmed is not True:
        raise ValueError("Cần xác nhận doanh thu USD, thứ hạng trung bình và URL nguồn cùng phạm vi/kỳ đo")
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = [dict(row) for row in conn.execute("SELECT * FROM revenue_calibration ORDER BY id")]
        preview = _csv_preview(csv_text, scope, existing)
        if not preview["valid"]:
            raise ValueError("CSV có lỗi; không dòng nào được nhập. Hãy xem trước lại")
        if not preview_token or preview_token != preview["preview_token"]:
            raise ValueError("Nội dung hoặc dữ liệu đã thay đổi từ lần xem trước; hãy xem trước lại")
        ids = [_insert_point(conn, row["point"]) for row in preview["rows"]]
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    invalidate_cache()
    return {"inserted": len(ids), "ids": ids, "scope": preview["scope"], "report": get_report()}


def _compute_factors(points: List[Dict[str, Any]]) -> Dict[str, Any]:
    # Retain the legacy platform namespace for old clients, but exact-store
    # factors must meet the same admission rules as the readiness report.
    eligible = _eligible_points(points)
    points = [point for point in points if point.get("platform") not in EXACT_PLATFORMS] + eligible
    by_key = {}
    by_platform = {}
    point_counts = {}
    for p in points:
        if p.get("is_validation"):
            continue
        if any(v.get("is_validation") and v["platform"] == p["platform"]
               and (v.get("ranking_type") or "top_grossing") == (p.get("ranking_type") or "top_grossing")
               and _game_key(v) == _game_key(p) for v in points):
            continue
        model = _model_monthly(p)
        if model <= 0:
            continue
        ratio = p["actual_monthly_revenue"] / model
        rtype = p.get("ranking_type") or "top_grossing"
        key = (p["platform"], p["country"], rtype)
        by_key.setdefault(key, {}).setdefault(_game_key(p), []).append(ratio)
        by_platform.setdefault((p["platform"], rtype), {}).setdefault(_game_key(p), []).append(ratio)
        point_counts[key] = point_counts.get(key, 0) + 1
    median_games = lambda groups: statistics.median(statistics.median(values) for values in groups.values())
    return {
        "country": {k: _clamp(median_games(v)) for k, v in by_key.items() if len(v) >= MIN_POINTS_PER_COUNTRY},
        "platform": {k: _clamp(median_games(v)) for k, v in by_platform.items() if len(v) >= MIN_POINTS_PLATFORM_WIDE},
        "counts": {k: len(v) for k, v in by_key.items()},
        "point_counts": point_counts,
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
    eligible_ids = {point["id"] for point in _eligible_points(points)}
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
            "source_verified": False,
            "eligible_for_readiness": p["id"] in eligible_ids,
        })
    return {
        "points": rows,
        "readiness": dataset_readiness(points),
        "factors": [
            {"platform": k[0], "country": k[1], "ranking_type": k[2], "factor": round(v, 3), "points": f["counts"].get(k, 0)}
            for k, v in sorted(f["country"].items())
        ],
        "platform_factors": {f"{k[0]}:{k[1]}": round(v, 3) for k, v in f["platform"].items()},
        "validation": {
            "points": sum(r["evaluation_role"] == "validation" and r["eligible_for_readiness"] for r in rows),
            "mape_pct": round(statistics.mean(abs(r["calibrated_error_pct"]) for r in rows if r["evaluation_role"] == "validation" and r["eligible_for_readiness"]), 1) if any(r["evaluation_role"] == "validation" and r["eligible_for_readiness"] for r in rows) else None,
            "note": "Sai số chỉ tính trên điểm kiểm định riêng đáp ứng phạm vi, nguồn và kỳ đo; URL do người dùng cung cấp, chưa được hệ thống xác minh nội dung.",
        },
        "bounds": [MIN_FACTOR, MAX_FACTOR],
    }

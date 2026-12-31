"""Configurable, authenticated CSV chart feed using the same validation as manual imports."""

import csv
import json
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from string import Formatter
from urllib.parse import urlparse

import httpx

from app import config
from app.services.chart_sources import parse_android_csv

DEFAULTS = {"enabled": False, "source_name": "", "feed_url": "", "source_url": "",
            "top_n": 50, "countries": ["vn", "us"], "ranking_types": ["top_free", "top_grossing"],
            "verified": False, "token": ""}


def source_settings(public=False):
    path = config.DB_PATH.parent / "android_source.json"
    values = dict(DEFAULTS)
    if path.exists():
        values.update(json.loads(path.read_text(encoding="utf-8")))
    if public:
        token = values.pop("token", "")
        values["has_token"] = bool(token)
    return values


def source_fingerprint(settings):
    public = {key: value for key, value in settings.items() if key != "token"}
    return hashlib.sha256(json.dumps(public, sort_keys=True).encode()).hexdigest()


def _validate_url(template):
    try:
        fields = list(Formatter().parse(template))
        if any(name not in (None, "country", "ranking_type", "date") or spec or conversion
               for _, name, spec, conversion in fields):
            raise ValueError()
        parsed = urlparse(template.format(country="vn", ranking_type="top_free", date=date.today().isoformat()))
        parsed.port  # Reject malformed ports before making a network request.
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError()
    except (ValueError, KeyError, IndexError):
        raise ValueError("URL HTTP(S) chỉ hỗ trợ {country}, {ranking_type}, {date}; không chứa thông tin đăng nhập.") from None


def _validated_settings(payload, require_connection=False):
    values = {**source_settings(), **{k: v for k, v in payload.items() if k in DEFAULTS and v is not None}}
    values["source_name"] = values["source_name"].strip()
    values["feed_url"] = values["feed_url"].strip()
    values["source_url"] = values["source_url"].strip()
    if require_connection or values["enabled"] or values["feed_url"]:
        if not values["feed_url"]:
            raise ValueError("Chưa có URL feed Android để kiểm tra. Bổ sung nguồn bạn có quyền sử dụng.")
        _validate_url(values["feed_url"])
        _validate_url(values["source_url"])
        if not values["verified"] or not values["source_name"]:
            raise ValueError("Cần tên nguồn và xác nhận đây là BXH theo quốc gia, không phải kết quả tìm kiếm.")
    allowed = {c["code"] for c in config.SUPPORTED_COUNTRIES} - {"global"}
    if not values["countries"] or not set(values["countries"]).issubset(allowed):
        raise ValueError("Chọn ít nhất một quốc gia hợp lệ cho nguồn Android.")
    if not values["ranking_types"] or not set(values["ranking_types"]).issubset({"top_free", "top_grossing"}):
        raise ValueError("Chọn Top Free hoặc Top Grossing.")
    values["countries"] = sorted(set(values["countries"]))
    values["ranking_types"] = sorted(set(values["ranking_types"]))
    if isinstance(values["top_n"], bool) or not isinstance(values["top_n"], int) or not 1 <= values["top_n"] <= 1000:
        raise ValueError("Top N phải trong 1–1000.")
    return values


def save_source_settings(payload):
    values = _validated_settings(payload)
    path = config.DB_PATH.parent / "android_source.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return source_settings(public=True)


def _fetch_chart(settings, country, ranking_type, day, client):
    raw_type = ranking_type.removeprefix("external_")
    if country not in settings["countries"] or raw_type not in settings["ranking_types"]:
        raise ValueError("Quốc gia hoặc loại bảng chưa được chọn trong cấu hình nguồn Android.")
    arguments = {"country": country, "ranking_type": raw_type, "date": day}
    url = settings["feed_url"].format(**arguments)
    source_url = settings["source_url"].format(**arguments)
    headers = {"Accept": "text/csv"}
    if settings["token"]:
        headers["Authorization"] = "Bearer " + settings["token"]
    try:
        # Stream and cap the response before decoding. Never include credentials/URLs in errors.
        with client.stream("GET", url, headers=headers) as response:
            response.raise_for_status()
            chunks, size = [], 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > 2 * 1024 * 1024:
                    raise ValueError("Feed CSV vượt quá 2 MB.")
                chunks.append(chunk)
        text = b"".join(chunks).decode("utf-8-sig")
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
        raise ValueError("Không đọc được feed Android; kiểm tra kết nối, quyền truy cập và định dạng CSV UTF-8.") from None
    try:
        parsed = parse_android_csv(text, settings["source_name"], source_url, settings["top_n"], True, settings["verified"])
    except (ValueError, csv.Error):
        raise ValueError("Feed Android không hợp lệ: kiểm tra định dạng và các cột CSV theo file mẫu.") from None
    if parsed["errors"]:
        # Parser errors may quote arbitrary cells returned by the provider. Keep credentials and
        # remote response bodies out of both the preview and persisted crawl error messages.
        raise ValueError("Feed Android không hợp lệ: kiểm tra cột CSV, giá trị, game/rank trùng và đầy đủ rank 1–N.")
    expected = (country, "external_" + raw_type, day)
    if set(parsed["groups"]) != {expected}:
        raise ValueError("Feed phải chứa đúng quốc gia, loại bảng và ngày hôm nay được yêu cầu.")
    return parsed["groups"][expected]


def fetch_chart(country, ranking_type, client=None):
    settings = _validated_settings({})
    if not settings["enabled"]:
        raise ValueError("Nguồn Android tự động đang tắt.")
    own_client = client is None
    client = client or httpx.Client(timeout=30, follow_redirects=False)
    try:
        return _fetch_chart(settings, country, ranking_type, date.today().isoformat(), client)
    finally:
        if own_client:
            client.close()


def test_source_settings(payload, client=None):
    """Read the proposed feed without changing settings, chart runs or snapshots."""
    settings = _validated_settings(payload, require_connection=True)
    day = date.today().isoformat()
    own_client = client is None
    client = client or httpx.Client(timeout=15, follow_redirects=False)

    def check(scope):
        country, ranking_type = scope
        result = {"country": country, "ranking_type": ranking_type, "snapshot_date": day,
                  "top_n": settings["top_n"], "valid": False, "rows_count": 0}
        try:
            rows = _fetch_chart(settings, country, ranking_type, day, client)
            return {**result, "valid": True, "rows_count": len(rows)}
        except ValueError as exc:
            return {**result, "error": str(exc)}

    scopes = [(country, ranking_type) for country in settings["countries"]
              for ranking_type in settings["ranking_types"]]
    try:
        with ThreadPoolExecutor(max_workers=min(4, len(scopes))) as pool:
            checks = list(pool.map(check, scopes))
    finally:
        if own_client:
            client.close()
    return {"valid": all(row["valid"] for row in checks), "checks": checks,
            "checked_at": datetime.now().isoformat(timespec="seconds"), "saved": False,
            "provenance_note": "Chỉ xác nhận kết nối và cấu trúc các bảng hôm nay tại thời điểm kiểm tra. "
                "Chưa kiểm chứng độc lập nguồn gốc BXH, quyền sử dụng, độ đúng thứ hạng hoặc tính ổn định theo thời gian. "
                "Không lưu cấu hình, token hay dữ liệu BXH; kiểm tra thành công không tự bật crawl."}

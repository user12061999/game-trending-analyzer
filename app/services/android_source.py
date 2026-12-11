"""Configurable, authenticated CSV chart feed using the same validation as manual imports."""

import json
import hashlib
from datetime import date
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
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError()
    except (ValueError, KeyError, IndexError):
        raise ValueError("URL HTTP(S) chỉ hỗ trợ {country}, {ranking_type}, {date}; không chứa thông tin đăng nhập.") from None


def save_source_settings(payload):
    values = {**source_settings(), **{k: v for k, v in payload.items() if k in DEFAULTS and v is not None}}
    values["source_name"] = values["source_name"].strip()
    values["feed_url"] = values["feed_url"].strip()
    values["source_url"] = values["source_url"].strip()
    if values["enabled"] or values["feed_url"]:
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
    path = config.DB_PATH.parent / "android_source.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return source_settings(public=True)


def fetch_chart(country, ranking_type, client=None):
    settings = source_settings()
    if not settings["enabled"]:
        raise ValueError("Nguồn Android tự động đang tắt.")
    day = date.today().isoformat()
    raw_type = ranking_type.removeprefix("external_")
    arguments = {"country": country, "ranking_type": raw_type, "date": day}
    url = settings["feed_url"].format(**arguments)
    source_url = settings["source_url"].format(**arguments)
    headers = {"Accept": "text/csv"}
    if settings["token"]:
        headers["Authorization"] = "Bearer " + settings["token"]
    own_client = client is None
    client = client or httpx.Client(timeout=30, follow_redirects=False)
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
    except (httpx.HTTPError, UnicodeError):
        raise ValueError("Không đọc được feed Android; kiểm tra kết nối, quyền truy cập và định dạng CSV UTF-8.") from None
    finally:
        if own_client:
            client.close()
    parsed = parse_android_csv(text, settings["source_name"], source_url, settings["top_n"], True, settings["verified"])
    if parsed["errors"]:
        raise ValueError("Feed Android không hợp lệ: " + "; ".join(parsed["errors"][:3]))
    expected = (country, "external_" + raw_type, day)
    if set(parsed["groups"]) != {expected}:
        raise ValueError("Feed phải chứa đúng quốc gia, loại bảng và ngày hôm nay được yêu cầu.")
    return parsed["groups"][expected]

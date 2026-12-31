"""Steam's public review service, shared by analysis, live cards and Watchlist.

See https://partner.steamgames.com/doc/webapi/IUserReviewsService.
The former store /appreviews endpoint is deprecated; this service needs no key.
"""

import json
import re
from urllib.parse import urlencode

import httpx

ENDPOINT = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"


class SteamReviewsError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def fetch_steam_reviews(app_id, limit=50, filter=1):
    """Return a validated payload, or raise; an empty sample is a valid result.

    Filter 1 selects recent reviews; filter 0 supplies the all-time summary.
    Steam recommendations are votes, never native five-star ratings.
    """
    gid = str(app_id)
    if (not re.fullmatch(r"[0-9]{1,10}", gid) or not 0 < int(gid) <= 4294967295
            or type(limit) is not int or not 1 <= limit <= 100 or filter not in (0, 1, 2)):
        raise SteamReviewsError("invalid_request", "AppID Steam hoặc tham số lấy đánh giá không hợp lệ.")
    params = {
        "appid": int(gid), "filter": filter, "languages": ["all"],
        "review_type": 0, "purchase_type": 1, "num_per_page": limit,
    }
    source = ENDPOINT + "?" + urlencode({"input_json": json.dumps(params, separators=(",", ":"))})
    try:
        with httpx.Client(timeout=8, follow_redirects=False,
                          headers={"User-Agent": "GameMarketRadar/1.2"}) as client:
            response = client.get(source)
    except httpx.TimeoutException as exc:
        raise SteamReviewsError("timeout", "Steam phản hồi quá thời gian chờ; hãy thử lại sau.") from exc
    except httpx.RequestError as exc:
        raise SteamReviewsError("network_error", "Không kết nối được nguồn đánh giá Steam từ mạng hiện tại.") from exc
    if response.status_code == 429:
        raise SteamReviewsError("rate_limited", "Steam đang giới hạn lượt truy cập; hãy thử lại sau.")
    if 300 <= response.status_code < 400:
        raise SteamReviewsError("redirected", "Steam chuyển hướng khỏi API đánh giá; chưa lấy được dữ liệu.")
    if response.status_code in (401, 403):
        raise SteamReviewsError("access_denied", "Steam từ chối truy cập nguồn đánh giá từ mạng hiện tại.")
    if response.status_code != 200:
        raise SteamReviewsError("http_error", f"Nguồn đánh giá Steam trả lỗi HTTP {response.status_code}.")
    try:
        data = response.json()
        body = data.get("response") if isinstance(data, dict) else None
        if not isinstance(body, dict) or not isinstance(body.get("query_summary"), dict):
            raise ValueError("Missing response or summary")
        summary = dict(body["query_summary"])
        # Protobuf JSON may omit zero-valued fields. The summary must still
        # identify the result; an empty/error object is not evidence of zero.
        if not ({"total_reviews", "review_score_desc"} & summary.keys()):
            raise ValueError("Unrecognized summary")
        for key in ("total_reviews", "total_positive", "total_negative"):
            value = summary.setdefault(key, 0)
            if type(value) is not int or value < 0:
                raise ValueError("Invalid count")
        if summary["total_positive"] + summary["total_negative"] != summary["total_reviews"]:
            raise ValueError("Inconsistent counts")
        if not isinstance(summary.get("review_score_desc", ""), str):
            raise ValueError("Invalid description")
        rows = body.get("reviews", [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError("Invalid sample")
        for row in rows:
            if (not isinstance(row, dict) or not isinstance(row.get("review"), str)
                    or type(row.get("voted_up")) is not bool
                    or not str(row.get("recommendationid", "")).isdigit()):
                raise ValueError("Invalid review")
    except (ValueError, TypeError) as exc:
        raise SteamReviewsError("invalid_response", "Steam không trả dữ liệu đánh giá hợp lệ; không thể kết luận game chưa có review.") from exc
    return {"reviews": rows, "query_summary": summary, "source_url": source}

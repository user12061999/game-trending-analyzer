"""The public Steam review service distinguishes valid zeroes from unavailable data."""

import json

import httpx
import pytest

from app.crawlers import steam_reviews
from app.crawlers.steam_reviews import SteamReviewsError, fetch_steam_reviews

HTTP_CLIENT = httpx.Client


def _payload(reviews=None):
    return {"response": {
        "query_summary": {"review_score_desc": "Mixed", "total_reviews": 10,
                          "total_positive": 6, "total_negative": 4},
        "reviews": reviews or [],
    }}


def _review(voted_up=False):
    return {"recommendationid": "123456789", "voted_up": voted_up,
            "review": "Fun with friends" if voted_up else "Crashes on start",
            "timestamp_created": 1700000000, "author": {"steamid": "76561198000000000"}}


def _mock_remote(monkeypatch, handler):
    def client(**options):
        return HTTP_CLIENT(transport=httpx.MockTransport(handler), **options)

    monkeypatch.setattr(steam_reviews.httpx, "Client", client)


def test_public_endpoint_uses_documented_enums_without_an_api_key(monkeypatch):
    requests = []
    payload = _payload([_review()])

    def remote(request):
        requests.append(request)
        return httpx.Response(200, json=payload)

    _mock_remote(monkeypatch, remote)
    result = fetch_steam_reviews(730, limit=25)

    assert len(requests) == 1
    request = requests[0]
    assert request.url.scheme == "https"
    assert request.url.host == "api.steampowered.com"
    assert request.url.path == "/IUserReviewsService/GetAppReviews/v1/"
    assert set(request.url.params) == {"input_json"}
    assert json.loads(request.url.params["input_json"]) == {
        "appid": 730, "filter": 1, "languages": ["all"],
        "review_type": 0, "purchase_type": 1, "num_per_page": 25,
    }
    assert "authorization" not in request.headers
    assert result["reviews"] == payload["response"]["reviews"]
    assert result["query_summary"] == payload["response"]["query_summary"]
    assert result["source_url"] == str(request.url)


def test_valid_empty_response_normalizes_omitted_protobuf_zero_fields(monkeypatch):
    _mock_remote(monkeypatch, lambda request: httpx.Response(200, json={
        "response": {"query_summary": {"review_score_desc": "No user reviews"}},
    }))
    result = fetch_steam_reviews(730)
    assert result["reviews"] == []
    assert result["query_summary"] == {"review_score_desc": "No user reviews",
                                        "total_reviews": 0, "total_positive": 0, "total_negative": 0}


@pytest.mark.parametrize("filter_value", [0, 2])
def test_supported_summary_and_updated_filters_are_forwarded(monkeypatch, filter_value):
    def remote(request):
        assert json.loads(request.url.params["input_json"])["filter"] == filter_value
        return httpx.Response(200, json=_payload())

    _mock_remote(monkeypatch, remote)
    fetch_steam_reviews(730, filter=filter_value)


@pytest.mark.parametrize("options", [
    {"app_id": "ios_730"}, {"app_id": 0}, {"app_id": -1}, {"app_id": 4294967296},
    {"app_id": "730/path"}, {"app_id": True},
    {"app_id": 730, "limit": 0}, {"app_id": 730, "limit": 101},
    {"app_id": 730, "limit": "50"}, {"app_id": 730, "limit": True},
    {"app_id": 730, "filter": 3},
])
def test_invalid_request_is_rejected_without_contacting_steam(monkeypatch, options):
    _mock_remote(monkeypatch, lambda request: pytest.fail("Invalid input must not reach Steam"))
    with pytest.raises(SteamReviewsError) as error:
        fetch_steam_reviews(**options)
    assert error.value.code == "invalid_request"


@pytest.mark.parametrize("status,code", [
    (302, "redirected"), (401, "access_denied"), (403, "access_denied"),
    (429, "rate_limited"), (500, "http_error"),
])
def test_http_failures_are_not_empty_samples_or_raw_response_leaks(monkeypatch, status, code):
    _mock_remote(monkeypatch, lambda request: httpx.Response(status, text="private remote diagnostic",
                                                           headers={"Location": "https://example.test/unexpected"}))
    with pytest.raises(SteamReviewsError) as error:
        fetch_steam_reviews(730)
    assert error.value.code == code
    assert "private remote diagnostic" not in str(error.value)
    assert "example.test" not in str(error.value)


@pytest.mark.parametrize("exception,code", [
    (httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "network_error"),
])
def test_transport_failures_have_actionable_safe_diagnostics(monkeypatch, exception, code):
    def remote(request):
        raise exception("private transport diagnostic", request=request)

    _mock_remote(monkeypatch, remote)
    with pytest.raises(SteamReviewsError) as error:
        fetch_steam_reviews(730)
    assert error.value.code == code
    assert str(error.value)
    assert "private transport diagnostic" not in str(error.value)


@pytest.mark.parametrize("payload", [
    {}, [], {"response": {}}, {"response": {"query_summary": {}}},
    {"response": {"query_summary": []}},
    {"response": {"query_summary": {"total_reviews": "10"}}},
    {"response": {"query_summary": {"total_reviews": -1}}},
    {"response": {"query_summary": {"total_reviews": 10, "total_positive": 6}}},
    {"response": {"query_summary": {"total_reviews": 0}, "reviews": {}}},
    _payload([{**_review(), "voted_up": "false"}]),
    _payload([{**_review(), "recommendationid": "not-an-id"}]),
    _payload([{**_review(), "review": None}]),
])
def test_malformed_payload_is_unavailable_instead_of_zero(monkeypatch, payload):
    _mock_remote(monkeypatch, lambda request: httpx.Response(200, json=payload))
    with pytest.raises(SteamReviewsError) as error:
        fetch_steam_reviews(730)
    assert error.value.code == "invalid_response"


def test_html_response_is_unavailable(monkeypatch):
    _mock_remote(monkeypatch, lambda request: httpx.Response(200, text="<html>Storefront</html>"))
    with pytest.raises(SteamReviewsError) as error:
        fetch_steam_reviews(730)
    assert error.value.code == "invalid_response"


def test_review_analysis_does_not_keep_an_error_from_the_previous_request(monkeypatch):
    from app.analytics import review_miner

    outcomes = iter([SteamReviewsError("timeout", "Steam request timed out"),
                     {"reviews": []}, {"reviews": [_review(False), _review(True)]}])

    def fetch(*args, **kwargs):
        result = next(outcomes)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(review_miner, "fetch_steam_reviews", fetch)
    miner = review_miner.ReviewMiner.__new__(review_miner.ReviewMiner)
    unavailable = miner.analyze_reviews("730", platform="pc_steam")
    empty = miner.analyze_reviews("730", platform="pc_steam")
    available = miner.analyze_reviews("730", platform="pc_steam")

    assert unavailable["status"] == "unavailable" and unavailable["error_code"] == "timeout"
    assert unavailable["sample_reviews"] == [] and unavailable["average_rating"] is None
    assert empty["status"] == "no_reviews" and not empty.get("error_code")
    assert empty["review_source"] == "Steam"
    assert available["status"] == "ok" and not available.get("error_code")
    assert available["total_reviews_analyzed"] == 2
    assert available["sentiment"]["positive_count"] == available["sentiment"]["negative_count"] == 1
    assert all(result["is_steam_vote_mapping"] for result in (unavailable, empty, available))


def test_live_summary_preserves_unavailable_zero_and_observed_totals(monkeypatch):
    from app.crawlers import steam_api_connector

    source = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/?input_json=fixture"
    outcomes = iter([
        SteamReviewsError("rate_limited", "Steam is temporarily limiting requests"),
        {"query_summary": {"total_reviews": 0, "total_positive": 0, "total_negative": 0}, "source_url": source},
        {"query_summary": _payload()["response"]["query_summary"], "source_url": source},
    ])
    calls = []

    def fetch(app_id, limit, filter):
        calls.append((app_id, limit, filter))
        result = next(outcomes)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(steam_api_connector, "fetch_steam_reviews", fetch)
    connector = steam_api_connector.SteamAPIConnector.__new__(steam_api_connector.SteamAPIConnector)
    unavailable = connector.fetch_reviews_summary(730)
    empty = connector.fetch_reviews_summary(730)
    available = connector.fetch_reviews_summary(730)

    assert calls == [(730, 1, 0)] * 3  # Summary is all-time, independently of the recent review sample.
    assert unavailable["status"] == "OFFLINE" and unavailable["error_code"] == "rate_limited"
    assert unavailable["error"] == "Steam is temporarily limiting requests"
    assert all(unavailable[key] is None for key in ("total_reviews", "total_positive", "total_negative", "positive_percent"))
    assert empty["status"] == "LIVE_SUCCESS" and empty["total_reviews"] == 0
    assert empty["positive_percent"] is None and not empty.get("error_code")
    assert available["status"] == "LIVE_SUCCESS" and available["total_reviews"] == 10
    assert available["positive_percent"] == 60.0
    assert available["review_score_desc"] == "Mixed"
    assert available["source_url"] == source and not available.get("error_code")

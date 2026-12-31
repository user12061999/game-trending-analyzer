"""Steam review errors must remain distinct from a successful empty watch sample."""

from datetime import datetime, timedelta, timezone

import pytest

from app.analytics.review_trends import compare_reviews
from app.crawlers.steam_reviews import SteamReviewsError
from app.database.db import get_db_connection
from app.services import store_client
from app.services.store_client import StoreClient
from app.services.watch_monitor import observe_target
from app.services.watch_targets import upsert_target


def _steam_target():
    return {"game_id": "730", "platform": "pc_steam", "country": "global"}


def _raw_review(voted_up=True):
    return {
        "recommendationid": "123456789",
        "timestamp_created": int((datetime.now(timezone.utc) - timedelta(days=1)).timestamp()),
        "voted_up": voted_up,
        "review": "Fun with friends" if voted_up else "Crash after update",
        "author": {"steamid": "76561198000000000"},
    }


@pytest.mark.parametrize("voted_up,rating", [(True, 5), (False, 1)])
def test_store_client_normalizes_official_steam_review_sample(monkeypatch, voted_up, rating):
    calls = []
    raw = _raw_review(voted_up)

    def fetch(app_id, limit):
        calls.append((app_id, limit))
        return {"reviews": [raw], "query_summary": {}, "source_url": "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"}

    monkeypatch.setattr(store_client, "fetch_steam_reviews", fetch)
    client = StoreClient()
    monkeypatch.setattr(client, "_json", lambda *a, **k: pytest.fail("Steam reviews must use the shared endpoint client"))
    sample = client.reviews(_steam_target(), limit=25)

    assert calls == [("730", 25)]
    assert len(sample) == 1
    assert sample[0]["review_id"] == raw["recommendationid"]
    assert sample[0]["published_at"] == datetime.fromtimestamp(raw["timestamp_created"], timezone.utc).isoformat(timespec="seconds")
    assert sample[0]["rating"] == rating
    assert sample[0]["content"] == raw["review"]
    assert sample[0]["source_url"] == "https://steamcommunity.com/profiles/76561198000000000/recommended/730/"


def test_watch_monitor_records_steam_unavailability_without_losing_saved_reviews(temp_db, monkeypatch):
    target = upsert_target({**_steam_target(), "title": "Counter-Strike 2", "ranking_type": "most_played"})
    outcomes = iter([
        {"reviews": [_raw_review()]},
        SteamReviewsError("http_error", "Steam review endpoint returned HTTP 503"),
        {"reviews": []},
    ])

    def fetch(*args, **kwargs):
        result = next(outcomes)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(store_client, "fetch_steam_reviews", fetch)
    client = StoreClient()
    monkeypatch.setattr(client, "metadata", lambda target: {"title": "Counter-Strike 2", "source_url": "https://store.steampowered.com/app/730"})

    assert observe_target(target, client)["review_status"] == "success"
    assert observe_target(target, client)["review_status"] == "failed"
    assert observe_target(target, client)["review_status"] == "success"

    conn = get_db_connection()
    try:
        fetches = [dict(row) for row in conn.execute("SELECT status,items_count,error FROM review_fetches ORDER BY id")]
        assert conn.execute("SELECT COUNT(*) FROM store_reviews WHERE game_id='730'").fetchone()[0] == 1
    finally:
        conn.close()
    assert [(row["status"], row["items_count"]) for row in fetches] == [("success", 1), ("failed", 0), ("success", 0)]
    assert "HTTP 503" in fetches[1]["error"]
    assert fetches[0]["error"] is None and fetches[2]["error"] is None
    comparison = compare_reviews("730", "pc_steam", "global")
    assert comparison["after"]["reviews"] == 1
    assert comparison["recent_fetches"][1]["error"] == fetches[1]["error"]


def test_app_store_watch_reviews_keep_existing_source_and_rating(monkeypatch):
    source = "https://itunes.apple.com/vn/rss/customerreviews/id=123/sortBy=mostRecent/json"
    client = StoreClient()
    monkeypatch.setattr(store_client, "fetch_steam_reviews", lambda *a, **k: pytest.fail("Mobile reviews must not use Steam"))
    monkeypatch.setattr(client, "_json", lambda url: {"feed": {"entry": [{
        "id": {"label": "ios-review"}, "updated": {"label": "2026-01-02T03:04:05Z"},
        "im:rating": {"label": "2"}, "title": {"label": "Bug"},
        "content": {"label": "Crash on start"}, "im:version": {"label": "1.2"},
    }]}})

    sample = client.reviews({"game_id": "ios_123", "platform": "mobile_appstore", "country": "vn"})
    assert sample == [{"review_id": "ios-review", "published_at": "2026-01-02T03:04:05+00:00",
                       "rating": 2, "title": "Bug", "content": "Crash on start",
                       "version": "1.2", "source_url": source}]

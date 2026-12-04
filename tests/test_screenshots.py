"""Tests for real store gameplay screenshot fetcher and API endpoint."""

from fastapi.testclient import TestClient

from app.crawlers import media_fetcher
from tests.conftest import make_record, days_ago


class _FakeResp:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_appstore_screenshots_cached(temp_db, monkeypatch):
    calls = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            calls.append(url)
            return _FakeResp(
                200,
                {
                    "results": [
                        {
                            "screenshotUrls": [
                                "https://img.test/1.jpg",
                                "https://img.test/2.jpg",
                            ],
                            "ipadScreenshotUrls": ["https://img.test/ipad.jpg"],
                        }
                    ]
                },
            )

    monkeypatch.setattr(media_fetcher.httpx, "Client", FakeClient)

    first = media_fetcher.fetch_game_screenshots("ios_12345", platform="mobile_appstore", country="vn", limit=5)
    assert first["cached"] is False
    assert first["source"] == "Apple App Store"
    assert first["screenshots"] == ["https://img.test/1.jpg", "https://img.test/2.jpg", "https://img.test/ipad.jpg"]
    assert len(calls) == 1

    # Second call reads from SQLite cache without making another HTTP request
    second = media_fetcher.fetch_game_screenshots("ios_12345", platform="mobile_appstore", country="vn", limit=2)
    assert second["cached"] is True
    assert second["screenshots"] == ["https://img.test/1.jpg", "https://img.test/2.jpg"]
    assert len(calls) == 1


def test_googleplay_screenshots(temp_db, monkeypatch):
    monkeypatch.setattr(
        media_fetcher,
        "gp_app",
        lambda pkg, lang="en", country="us": {
            "screenshots": ["https://gp.test/s1.png", "https://gp.test/s2.png", "https://gp.test/s1.png"]
        },
    )
    res = media_fetcher.fetch_game_screenshots("gp_com.example.game", platform="mobile_googleplay", country="us")
    assert res["source"] == "Google Play Store"
    assert res["screenshots"] == ["https://gp.test/s1.png", "https://gp.test/s2.png"]


def test_steam_screenshots_endpoint(insert, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main.crawl_service, "start_schedule", lambda *a, **k: None)
    monkeypatch.setattr(main.crawl_service, "catch_up_if_needed", lambda: False)
    monkeypatch.setattr(main.orchestrator.mobile_radar_crawler, "run_radar_update", lambda: {})

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            return _FakeResp(
                200,
                {
                    "response": {
                        "store_items": [
                            {
                                "screenshots": {
                                    "all_ages_screenshots": [
                                        {"filename": "steam/apps/730/ss_1.jpg"},
                                        {"filename": "steam/apps/730/ss_2.jpg"},
                                    ]
                                }
                            }
                        ]
                    }
                },
            )

    monkeypatch.setattr(media_fetcher.httpx, "Client", FakeClient)

    insert([make_record("730", 1, days_ago(0), platform="pc_steam", country="global", ranking_type="most_played")])

    with TestClient(main.app) as client:
        resp = client.get("/api/game/730/screenshots?limit=4")
        assert resp.status_code == 200
        data = resp.json()
        assert data["source"] == "Steam Store API"
        assert data["screenshots"] == [
            media_fetcher.STEAM_ASSET_CDN + "steam/apps/730/ss_1.jpg",
            media_fetcher.STEAM_ASSET_CDN + "steam/apps/730/ss_2.jpg",
        ]

"""Proposed Android feeds can be checked without saving settings or market data."""

import csv
import io
import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database.db import get_db_connection
from app.services import android_source


def source(**changes):
    return {"enabled": False, "source_name": "Proposed licensed feed",
            "feed_url": "https://feed.example/{country}/{ranking_type}/{date}.csv",
            "source_url": "https://provider.example/charts/{country}/{ranking_type}",
            "countries": ["vn", "us"], "ranking_types": ["top_free", "top_grossing"],
            "top_n": 2, "verified": True, "token": "secret-bearer-test", **changes}


def chart(country="vn", kind="top_free", day=None, ranks=(1, 2), duplicate_game=False):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["snapshot_date", "country", "ranking_type", "rank", "game_id", "title"])
    for rank in ranks:
        writer.writerow([day or date.today().isoformat(), country, kind, rank,
                         f"com.example.game{1 if duplicate_game else rank}", "Game"])
    return stream.getvalue()


def assert_no_market_writes():
    conn = get_db_connection()
    try:
        for table in ("snapshots", "chart_runs", "chart_imports"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    finally:
        conn.close()


def test_preview_checks_every_selected_scope_with_unsaved_disabled_config(temp_db):
    requested = []

    def handler(request):
        country, kind, filename = request.url.path.strip("/").split("/")
        assert filename == date.today().isoformat() + ".csv"
        assert request.headers["authorization"] == "Bearer secret-bearer-test"
        requested.append((country, kind))
        return httpx.Response(200, text=chart(country, kind))

    with httpx.Client(transport=httpx.MockTransport(handler)) as remote:
        result = android_source.test_source_settings(source(), client=remote)
    assert result["valid"] and result["saved"] is False
    assert set(requested) == {(c, k) for c in ("vn", "us") for k in ("top_free", "top_grossing")}
    assert len(result["checks"]) == 4
    assert all(row["rows_count"] == row["top_n"] == 2 for row in result["checks"])
    assert "secret-bearer-test" not in json.dumps(result)
    assert not (temp_db.parent / "android_source.json").exists()
    assert not android_source.source_settings()["enabled"]
    assert_no_market_writes()


@pytest.mark.parametrize("changes", [
    {"country": "us"}, {"kind": "top_grossing"},
    {"day": (date.today() - timedelta(days=1)).isoformat()},
    {"ranks": (1,)}, {"ranks": (1, 1)}, {"duplicate_game": True},
])
def test_preview_rejects_mismatched_stale_partial_or_duplicate_chart(temp_db, changes):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text=chart(**changes)))) as remote:
        result = android_source.test_source_settings(source(countries=["vn"], ranking_types=["top_free"]), client=remote)
    assert not result["valid"] and not result["checks"][0]["valid"]
    assert result["checks"][0]["rows_count"] == 0
    assert result["checks"][0]["error"]
    assert_no_market_writes()


def test_preview_reports_partial_success_and_does_not_echo_remote_cells_or_token(temp_db):
    def handler(request):
        body = chart(kind="top_grossing") if "top_grossing" in request.url.path else chart(ranks=("secret-bearer-test",))
        return httpx.Response(200, text=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as remote:
        result = android_source.test_source_settings(source(countries=["vn"]), client=remote)
    assert not result["valid"]
    assert sum(row["valid"] for row in result["checks"]) == 1
    assert "secret-bearer-test" not in json.dumps(result)


@pytest.mark.parametrize("status,body", [(403, "secret-bearer-test"), (302, "secret-bearer-test"),
                                        (200, b"\xff"), (200, b"x" * (2 * 1024 * 1024 + 1))],
                         ids=["denied", "redirect", "non_utf8", "too_large"])
def test_preview_network_encoding_and_size_errors_are_safe(temp_db, status, body):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, content=body, headers={"Location": "https://other.example/secret-bearer-test"})

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as remote:
        result = android_source.test_source_settings(source(countries=["vn"], ranking_types=["top_free"]), client=remote)
    assert not result["valid"] and len(requests) == 1
    assert "secret-bearer-test" not in json.dumps(result)
    assert "feed.example" not in json.dumps(result)


def test_preview_preserves_existing_configuration_and_reuses_hidden_token(temp_db):
    android_source.save_source_settings(source(enabled=True, countries=["vn"], ranking_types=["top_free"]))
    settings_file = temp_db.parent / "android_source.json"
    before = settings_file.read_bytes()
    proposed = source(source_name="Unsaved change", countries=["vn"], ranking_types=["top_free"])
    proposed.pop("token")

    def handler(request):
        assert request.headers["authorization"] == "Bearer secret-bearer-test"
        return httpx.Response(200, text=chart())

    with httpx.Client(transport=httpx.MockTransport(handler)) as remote:
        result = android_source.test_source_settings(proposed, client=remote)
    assert result["valid"]
    assert settings_file.read_bytes() == before
    assert_no_market_writes()


def test_preview_api_validates_missing_source_without_request_and_runs_read_only(temp_db, monkeypatch):
    from app.routers.intelligence import router
    app = FastAPI()
    app.include_router(router)
    original = android_source.test_source_settings
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, text=chart())

    with httpx.Client(transport=httpx.MockTransport(handler)) as remote:
        monkeypatch.setattr(android_source, "test_source_settings", lambda payload: original(payload, client=remote))
        with TestClient(app) as api:
            invalid = api.post("/api/intelligence/android/source/test", json={})
            assert invalid.status_code == 422
            assert "Chưa có URL" in invalid.json()["detail"] and not calls
            result = api.post("/api/intelligence/android/source/test", json=source(countries=["vn"], ranking_types=["top_free"]))
            assert result.status_code == 200 and result.json()["valid"]
            assert "secret-bearer-test" not in result.text
    assert len(calls) == 1
    assert not (temp_db.parent / "android_source.json").exists()
    assert_no_market_writes()

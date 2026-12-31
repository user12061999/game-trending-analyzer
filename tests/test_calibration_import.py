"""Preview and atomic import of user-supplied, scoped calibration observations."""

import csv
import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.analytics import calibration
from app.routers.calibration import router
from app.database.db import get_db_connection

SCOPE = {"platform": "mobile_appstore", "country": "us", "ranking_type": "top_grossing"}


def row(title="Fixture game A", **changes):
    # Synthetic test observations never enter the user's database.
    return {"game_title": title, **SCOPE, "rank": 5, "actual_monthly_revenue": 100000,
            "currency": "USD", "period_start": (date.today() - timedelta(days=31)).isoformat(),
            "period_end": (date.today() - timedelta(days=1)).isoformat(),
            "source": "https://publisher.example/fixture-earnings", "is_validation": 0,
            "player_count": 0, "price": "", **changes}


def csv_text(*rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=calibration.CSV_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


@pytest.fixture
def api(temp_db):
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_template_has_no_fabricated_revenue_rows_and_empty_readiness_is_honest(api):
    response = api.get("/api/calibration/import-template")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    reader = csv.DictReader(io.StringIO(response.text.lstrip("\ufeff")))
    assert tuple(reader.fieldnames) == calibration.CSV_COLUMNS
    assert list(reader) == []
    readiness = api.get("/api/calibration/readiness", params=SCOPE).json()
    assert readiness["status"] == "needs_training_data"
    assert readiness["training_games"] == readiness["validation_games"] == 0
    assert readiness["missing_training_games"] == 3
    assert readiness["target_training_games"] == 5


def test_preview_is_read_only_and_import_requires_explicit_confirmation(api):
    data = csv_text(row())
    preview = api.post("/api/calibration/import/preview", json={"csv_text": data, "scope": SCOPE}).json()
    assert preview["valid"] and preview["row_count"] == 1
    assert preview["current_readiness"]["training_games"] == 0
    assert preview["proposed_readiness"]["training_games"] == 1
    assert calibration.list_points() == []
    assert calibration.get_factor(**SCOPE) == 1
    payload = {"csv_text": data, "scope": SCOPE, "preview_token": preview["preview_token"]}
    assert api.post("/api/calibration/import", json=payload).status_code == 400
    assert calibration.list_points() == []
    committed = api.post("/api/calibration/import", json={**payload, "confirmed": True})
    assert committed.status_code == 200
    assert committed.json()["inserted"] == len(calibration.list_points()) == 1


def test_whole_scoped_dataset_imports_once_and_validation_does_not_train(temp_db):
    training = [row(f"Fixture game {index}") for index in range(3)]
    validation = row("Held-out fixture", is_validation=1, actual_monthly_revenue=900000)
    data = csv_text(*training, validation)
    preview = calibration.preview_csv(data, SCOPE)
    assert preview["valid"]
    assert preview["proposed_readiness"]["status"] == "ready_for_review"
    report = calibration.import_csv(data, SCOPE, preview["preview_token"], confirmed=True)["report"]
    assert len(report["points"]) == 4
    assert report["factors"][0]["points"] == 3
    assert report["validation"]["points"] == 1
    assert report["readiness"]["scopes"][0]["training_games"] == 3
    expected = max(calibration.MIN_FACTOR, min(calibration.MAX_FACTOR, 100000 / calibration._model_monthly(training[0])))
    assert calibration.get_factor(**SCOPE) == pytest.approx(expected)
    assert not calibration.preview_csv(data, SCOPE)["valid"]
    with pytest.raises(ValueError):
        calibration.import_csv(data, SCOPE, preview["preview_token"], confirmed=True)
    assert len(calibration.list_points()) == 4


@pytest.mark.parametrize("changes", [
    {"actual_monthly_revenue": "NaN"}, {"actual_monthly_revenue": "inf"},
    {"actual_monthly_revenue": -1}, {"currency": "EUR"}, {"rank": 2.5},
    {"platform": "mobile"}, {"country": "global"}, {"country": "vn"},
    {"ranking_type": "search_free"}, {"source": ""},
    {"source": "https://user:password@publisher.example/report"},
    {"source": "javascript:alert(1)"}, {"period_start": ""},
    {"period_start": "not-a-date"}, {"is_validation": "maybe"},
    {"period_end": (date.today() + timedelta(days=1)).isoformat()},
    {"period_start": (date.today() - timedelta(days=400)).isoformat()},
])
def test_bad_row_prevents_the_entire_batch_without_preview_writes(temp_db, changes):
    data = csv_text(row(), row("Invalid fixture", **changes))
    preview = calibration.preview_csv(data, SCOPE)
    assert not preview["valid"] and preview["preview_token"] is None
    assert preview["errors"][0]["row_number"] == 3
    assert calibration.list_points() == []
    with pytest.raises(ValueError):
        calibration.import_csv(data, SCOPE, "0" * 64, confirmed=True)
    assert calibration.list_points() == []


def test_normalized_titles_cannot_duplicate_overlap_or_leak_across_sets(temp_db):
    original = row("Fixture   Game")
    calibration.add_point(original)
    for duplicate in (
        row(" fixture game "),
        row("FIXTURE GAME", period_start=(date.today() - timedelta(days=10)).isoformat()),
        row("fixture game", is_validation=1, country="vn",
            period_start=(date.today() - timedelta(days=70)).isoformat(),
            period_end=(date.today() - timedelta(days=40)).isoformat()),
    ):
        with pytest.raises(ValueError):
            calibration.add_point(duplicate)
    batch = calibration.preview_csv(csv_text(row("New game"), row("new GAME", is_validation=1)), SCOPE)
    assert not batch["valid"]
    assert len(calibration.list_points()) == 1


def test_multiple_periods_of_one_game_do_not_inflate_readiness_or_model_weight(temp_db):
    point = row("Repeated game")
    model = calibration._model_monthly(point)
    calibration.add_point({**point, "actual_monthly_revenue": model * 2})
    older = row("repeated GAME", period_start=(date.today() - timedelta(days=80)).isoformat(),
                period_end=(date.today() - timedelta(days=50)).isoformat())
    calibration.add_point({**older, "actual_monthly_revenue": calibration._model_monthly(older) * 4})
    assert calibration.scoped_readiness(SCOPE)["training_games"] == 1
    assert calibration.get_calibration_status(**SCOPE) == "limited_calibration"
    calibration.add_point(row("Another game", actual_monthly_revenue=model * 8))
    assert calibration.get_factor(**SCOPE) == pytest.approx(5.5)


def test_changed_database_or_csv_invalidates_confirmation_without_writes(temp_db):
    data = csv_text(row())
    preview = calibration.preview_csv(data, SCOPE)
    with pytest.raises(ValueError):
        calibration.import_csv(csv_text(row("Edited game")), SCOPE, preview["preview_token"], True)
    assert calibration.list_points() == []
    calibration.add_point(row("Independent new observation", country="vn"))
    with pytest.raises(ValueError):
        calibration.import_csv(data, SCOPE, preview["preview_token"], True)
    assert [p["game_title"] for p in calibration.list_points()] == ["Independent new observation"]


def test_database_failure_rolls_back_every_imported_row(temp_db, monkeypatch):
    data = csv_text(row("First game"), row("Second game"))
    preview = calibration.preview_csv(data, SCOPE)
    original_insert = calibration._insert_point
    count = 0

    def fail_second(conn, point):
        nonlocal count
        count += 1
        if count == 2:
            raise sqlite3.IntegrityError("simulated database write failure")
        return original_insert(conn, point)

    monkeypatch.setattr(calibration, "_insert_point", fail_second)
    with pytest.raises(sqlite3.IntegrityError):
        calibration.import_csv(data, SCOPE, preview["preview_token"], True)
    assert calibration.list_points() == []


def test_legacy_unscoped_points_are_not_ready_and_external_android_scope_is_exact(temp_db):
    calibration.add_point({"game_title": "Legacy fixture", "rank": 1, "actual_monthly_revenue": 1000})
    assert calibration.get_report()["readiness"]["ineligible_points"] == 1
    android = {"platform": "mobile_googleplay", "country": "vn", "ranking_type": "external_top_free"}
    android_row = row(**android)
    preview = calibration.preview_csv(csv_text(android_row), android)
    assert preview["valid"]
    calibration.import_csv(csv_text(android_row), android, preview["preview_token"], True)
    assert calibration.scoped_readiness(android)["training_games"] == 1
    assert calibration.scoped_readiness({**android, "ranking_type": "top_free"})["training_games"] == 0
    assert calibration.get_factor(**{**android, "ranking_type": "external_top_grossing"}) == 1


def test_csv_shape_limits_and_header_only_template_do_not_write(temp_db):
    preview = calibration.preview_csv(calibration.csv_template(), SCOPE)
    assert not preview["valid"]
    for text in ("game_title,rank\nA,1\n", calibration.csv_template().replace("game_title", "rank", 1),
                 csv_text(*[row(f"Game {index}") for index in range(101)])):
        with pytest.raises(ValueError):
            calibration.preview_csv(text, SCOPE)
    assert calibration.list_points() == []


def test_old_exact_store_points_without_source_do_not_set_factor_or_validation_error(temp_db):
    from app.database.db import get_db_connection

    conn = get_db_connection()
    try:
        for title, is_validation in [('Old training', 0), ('Old validation', 1)]:
            point = calibration._normalize_point(row(title, is_validation=is_validation))
            point['source'] = ''
            calibration._insert_point(conn, point)
        conn.commit()
    finally:
        conn.close()
    calibration.invalidate_cache()

    assert calibration.get_factor(**SCOPE) == 1
    report = calibration.get_report()
    assert report['readiness']['ineligible_points'] == 2
    assert report['factors'] == []
    assert report['validation']['points'] == 0
    assert report['validation']['mape_pct'] is None
    assert all(not point['source_verified'] and not point['eligible_for_readiness'] for point in report['points'])


def test_dashboard_exposes_matching_preview_controls_without_starting_crawls(temp_db):
    from bs4 import BeautifulSoup
    from app.main import app

    response = TestClient(app).get('/')
    assert response.status_code == 200
    soup = BeautifulSoup(response.text, 'html.parser')
    for element_id in ('calibImportForm', 'calibImportPlatform', 'calibImportCountry',
                       'calibImportChart', 'calibImportCsv', 'calibImportResults',
                       'calibImportConfirmed', 'calibImportCommit', 'calibDatasetReadiness'):
        assert len(soup.find_all(id=element_id)) == 1, element_id
    assert soup.find(id='calibImportCommit').has_attr('disabled')
    assert '/api/calibration/import/preview' in app.openapi()['paths']


def test_concurrent_confirmations_cannot_insert_the_same_dataset_twice(temp_db):
    data = csv_text(row())
    preview = calibration.preview_csv(data, SCOPE)

    def commit():
        try:
            return calibration.import_csv(data, SCOPE, preview["preview_token"], True)["inserted"]
        except ValueError:
            return 0

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(lambda _: commit(), range(2))) == [0, 1]
    assert len(calibration.list_points()) == 1


def test_invalid_older_exact_store_observations_do_not_train_or_evaluate(temp_db):
    point = row()
    model = calibration._model_monthly(point)
    calibration.add_point({**point, "actual_monthly_revenue": model * 2})
    calibration.add_point(row("Validation fixture", is_validation=1))
    conn = get_db_connection()
    try:
        conn.execute("UPDATE revenue_calibration SET source=''")
        conn.commit()
    finally:
        conn.close()
    calibration.invalidate_cache()
    report = calibration.get_report()
    assert calibration.get_factor(**SCOPE) == 1
    assert report["validation"]["mape_pct"] is None
    assert report["validation"]["points"] == 0
    assert report["readiness"]["ineligible_points"] == 2

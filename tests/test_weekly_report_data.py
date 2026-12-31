"""Weekly exports share observed data, explicit gaps, and public source citations."""

from datetime import date, datetime, timedelta

import pytest

from app.analytics.report_generator import ReportGenerator
from app.database.db import get_db_connection
from app.services.chart_sources import record_chart_run
from tests.conftest import make_record


def _report_count():
    conn = get_db_connection()
    try:
        return conn.execute("SELECT COUNT(*) FROM market_reports").fetchone()[0]
    finally:
        conn.close()


def test_weekly_data_distinguishes_observed_unverified_and_absent_dates(insert, today):
    source = "https://charts.example/current"
    current = [{**make_record(f"rank-{rank}", rank, today), "source_url": source, "rank_source": "official_chart"}
               for rank in range(1, 51)]
    unverified_day = today - timedelta(days=2)
    previous_day = today - timedelta(days=7)
    insert(current + [make_record("legacy", 1, unverified_day),
                      make_record("previous", 1, previous_day),
                      make_record("search-only", 1, today - timedelta(days=1),
                                  platform="mobile_googleplay", ranking_type="search_free")])
    record_chart_run(current, "mobile_appstore", "us", "top_grossing", 50)

    report = ReportGenerator().generate_market_report(today.isoformat(), period="weekly", persist=False)

    assert report["coverage"] == {"current_days": 2, "previous_days": 1}
    assert report["summary"] == {"unique_games": 51, "current_records": 51, "previous_records": 1}
    assert report["window"] == {"start": (today - timedelta(days=6)).isoformat(), "end": today.isoformat(),
                                "previous_start": (today - timedelta(days=13)).isoformat(),
                                "previous_end": previous_day.isoformat()}
    assert len(report["missing_dates"]["current"]) == 5
    assert len(report["missing_dates"]["previous"]) == 6
    assert (today - timedelta(days=1)).isoformat() in report["missing_dates"]["current"]
    assert unverified_day.isoformat() not in report["missing_dates"]["current"]
    daily = {item["date"]: item for item in report["coverage_audit"]["daily"]}
    assert daily[today.isoformat()]["complete_charts"] == 1
    assert daily[unverified_day.isoformat()]["unverified_charts"] == 1
    assert daily[(today - timedelta(days=1)).isoformat()]["complete_charts"] == 0
    assert daily[(today - timedelta(days=1)).isoformat()]["missing_charts"] == report["coverage_audit"]["expected_charts"]
    assert "cấu hình nguồn hiện tại" in " ".join(report["coverage_audit"]["limitations"])
    assert "Ngày chưa có quan sát BXH" in report["markdown"]
    assert "Không tạo thêm điểm cho ngày trống" in report["markdown"]
    assert "search-only" not in report["markdown"]
    assert "không phải số liệu thực tế" in report["data_note"]
    assert report["genre_trends"]["this_week"]["end"] == today.isoformat()
    assert datetime.fromisoformat(report["generated_at"]).date() == today


def test_weekly_sources_cover_both_windows_and_remove_private_parameters(insert, today):
    old_source = "https://source.example/previous?country=vn"
    current_source = "https://source.example/current?country=us&token=private-bearer&X-Amz-Signature=private-signature#private-fragment"
    insert([{**make_record("old", 1, today - timedelta(days=8)), "source_url": old_source},
            {**make_record("current", 1, today), "source_url": current_source},
            {**make_record("repeat", 2, today), "source_url": old_source},
            {**make_record("invalid", 3, today), "source_url": "javascript:private-script"},
            {**make_record("credentials", 4, today), "source_url": "https://user:private-password@example.com/chart"},
            {**make_record("sample", 1, today, platform="mobile_googleplay", ranking_type="search_free"),
             "source_url": "https://source.example/search"}])

    report = ReportGenerator().generate_market_report(today.isoformat(), period="weekly", persist=False)

    assert report["sources"] == ["https://source.example/current?country=us", old_source]
    assert old_source in report["markdown"]
    assert "private-" not in report["markdown"]
    assert "https://source.example/search" not in report["markdown"]


@pytest.mark.parametrize("period", ["daily", "weekly"])
def test_report_export_can_skip_persistence_without_changing_default(insert, today, period):
    insert([make_record("observed", 1, today)])
    generator = ReportGenerator()
    assert _report_count() == 0
    report = generator.generate_market_report(today.isoformat(), period=period, persist=False)
    assert report["period"] == period and _report_count() == 0
    generator.generate_market_report(today.isoformat(), period=period)
    assert _report_count() == 1


@pytest.mark.parametrize("end", [date(1, 1, 1), date(1, 1, 13), date.today() + timedelta(days=1)])
def test_weekly_invalid_window_is_rejected_before_date_arithmetic(temp_db, end):
    with pytest.raises(ValueError, match="Ngày cuối báo cáo tuần"):
        ReportGenerator().generate_market_report(end.isoformat(), period="weekly", persist=False)
    assert _report_count() == 0


def test_earliest_complete_weekly_window_is_supported_without_observations(temp_db):
    report = ReportGenerator().generate_market_report("0001-01-14", period="weekly", persist=False)
    assert report["window"]["previous_start"] == "0001-01-01"
    assert report["summary"] == {"unique_games": 0, "current_records": 0, "previous_records": 0}
    assert report["sources"] == []
    assert len(report["missing_dates"]["current"]) == len(report["missing_dates"]["previous"]) == 7
    assert _report_count() == 0

"""Weekly entries and exits require comparable, complete charts on both sides."""

import pytest

from app.analytics.report_generator import ReportGenerator
from app.services.chart_sources import record_chart_run
from tests.conftest import days_ago, make_record


def _chart(insert, age, games, *, country="us", top_n=2, complete=None):
    rows = [make_record(game, rank, days_ago(age), country=country) for rank, game in enumerate(games, 1)]
    insert(rows)
    record_chart_run(rows, "mobile_appstore", country, "top_grossing", top_n, complete=complete)


def _report():
    return ReportGenerator().generate_market_report(target_date=days_ago(0).isoformat(), period="weekly")


@pytest.mark.parametrize("partial_age", [0, 7])
def test_partial_chart_in_either_week_is_skipped_independently(insert, partial_age):
    for age, game in [(7, "old"), (0, "new")]:
        _chart(insert, age, [game] if age == partial_age else [game, "stay"])
        _chart(insert, age, [game, "stay"], country="vn")

    report = _report()
    assert [(g["country"], g["game_id"]) for g in report["entered"]] == [("vn", "new")]
    assert [(g["country"], g["game_id"]) for g in report["exited"]] == [("vn", "old")]
    by_country = {c["country"]: c for c in report["coverage_by_chart"]}
    assert by_country["us"]["skip_reason"] and not by_country["vn"]["skip_reason"]
    assert "Bỏ qua so sánh vào/rời Top" in report["markdown"]


@pytest.mark.parametrize("last_success_age", [0, 1])
def test_latest_failure_blocks_retained_or_stale_chart(insert, last_success_age):
    _chart(insert, 7, ["old", "stay"])
    _chart(insert, last_success_age, ["new", "stay"])
    record_chart_run([], "mobile_appstore", "us", "top_grossing", top_n=2, status="failed")

    report = _report()
    assert not report["entered"] and not report["exited"]
    assert "Chưa đủ dữ liệu để so sánh vào/rời Top" in report["markdown"]


def test_mismatched_top_sizes_are_not_compared(insert):
    _chart(insert, 7, ["old", "stay"])
    _chart(insert, 0, ["new", "stay", "extra"], top_n=3)

    report = _report()
    assert not report["entered"] and not report["exited"]
    assert "Top 2 sang Top 3" in report["markdown"]


def test_missing_ranks_or_explicitly_partial_import_block_comparison(insert):
    for country in ("vn", "us"):
        _chart(insert, 7, ["old", "stay"], country=country)
    _chart(insert, 0, ["new", "stay"], country="vn", complete=False)
    _chart(insert, 0, ["new", "stay"])
    insert([make_record("stay", 3, days_ago(0))])  # Metadata still says Top 2, but rank 2 is missing.

    report = _report()
    assert not report["entered"] and not report["exited"]


def test_legacy_official_chart_needs_all_fifty_ranks(insert):
    for age, game in [(7, "old"), (0, "new")]:
        insert([make_record(game, 1, days_ago(age))] +
               [make_record(str(rank), rank, days_ago(age)) for rank in range(2, 51)])
        insert([make_record(game, 1, days_ago(age), country="vn")])

    report = _report()
    assert [(g["country"], g["game_id"]) for g in report["entered"]] == [("us", "new")]
    assert [(g["country"], g["game_id"]) for g in report["exited"]] == [("us", "old")]


def test_external_chart_needs_matching_source_metadata_in_both_weeks(insert):
    for age, game in [(7, "old"), (0, "new")]:
        for country in ("vn", "us", "jp"):
            source = f"https://example.com/{country}/{days_ago(age)}"
            row = dict(make_record(game, 1, days_ago(age), country=country, platform="mobile_googleplay",
                                   ranking_type="external_top_free"), rank_source="external_chart", source_url=source)
            insert([row])
            if country == "jp" and not age:
                continue
            record_chart_run([row], "mobile_googleplay", country, "external_top_free", top_n=1,
                             source_name="android_csv", source_url="https://other.example" if country == "us" else source)

    report = _report()
    assert [(g["country"], g["game_id"]) for g in report["entered"]] == [("vn", "new")]
    assert [(g["country"], g["game_id"]) for g in report["exited"]] == [("vn", "old")]

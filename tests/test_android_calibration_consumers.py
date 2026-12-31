"""Imported external Android calibration keeps its scope through financial consumers."""

import csv
import io
from datetime import date, timedelta

import pytest

from app.analytics import calibration
from app.analytics.revenue_estimator import RevenueEstimator
from app.analytics.revenue_history_engine import RevenueHistoryEngine
from app.analytics.trend_analyzer import TrendAnalyzer
from app.data_quality import can_estimate
from tests.conftest import make_record


@pytest.mark.parametrize("base_type", ["top_free", "top_grossing"])
def test_imported_android_factor_reaches_rankings_details_and_history(insert, base_type):
    scope = {"platform": "mobile_googleplay", "country": "us", "ranking_type": "external_" + base_type}
    record = {**make_record("gp_com.example.game", 5, date.today(), **scope),
              "rank_source": "external_chart", "source_url": "https://provider.example/chart"}
    insert([record])
    assert not can_estimate(record)
    assert TrendAnalyzer().get_game_details(record["game_id"], **scope)["game"]["estimated_revenue_daily"] is None

    raw = RevenueEstimator.estimate_mobile_revenue(5, "us", base_type, calibrated=False)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=calibration.CSV_COLUMNS)
    writer.writeheader()
    for index in range(3):
        writer.writerow({"game_title": f"Training fixture {index}", **scope, "rank": 5,
                         "actual_monthly_revenue": raw["daily_revenue"] * 30 * 2, "currency": "USD",
                         "period_start": (date.today() - timedelta(days=30)).isoformat(),
                         "period_end": (date.today() - timedelta(days=1)).isoformat(),
                         "source": "https://publisher.example/earnings", "is_validation": 0,
                         "player_count": 0, "price": ""})
    content = output.getvalue()
    preview = calibration.preview_csv(content, scope)
    assert preview["valid"]
    calibration.import_csv(content, scope, preview["preview_token"], confirmed=True)

    assert calibration.get_factor(**scope) == 2
    assert can_estimate(record)
    model = RevenueEstimator.estimate_mobile_revenue(5, "us", scope["ranking_type"], platform=scope["platform"])
    assert model["daily_revenue"] == raw["daily_revenue"] * 2
    assert model["calibration_factor"] == 2 and model["calibration_status"] == "calibrated"

    analyzer = TrendAnalyzer()
    detail = analyzer.get_game_details(record["game_id"], **scope)["game"]
    assert detail["estimated_revenue_daily"] == model["daily_revenue"]
    assert detail["calibration_factor"] == 2
    rankings = analyzer.get_rankings(**scope)
    assert len(rankings) == 1 and rankings[0]["estimated_revenue_daily"] == model["daily_revenue"]
    history = RevenueHistoryEngine.get_game_revenue_history(record["game_id"], days=7, **scope)
    assert len(history["timeline"]) == 7
    assert all(row["daily_revenue"] == model["daily_revenue"] for row in history["timeline"])
    downloads = RevenueEstimator.estimate_mobile_downloads(5, "us", base_type)
    assert RevenueEstimator.estimate_mobile_downloads(5, "us", scope["ranking_type"]) == downloads
    assert all(row["daily_downloads"] == downloads["daily_downloads"] for row in history["timeline"])

    # The exact chart's observations cannot activate another definition or market.
    other_type = "external_top_free" if base_type == "top_grossing" else "external_top_grossing"
    assert not can_estimate({**record, "ranking_type": other_type})
    assert not can_estimate({**record, "country": "vn"})
    assert calibration.get_factor(**{**scope, "ranking_type": base_type}) == 1
    plain = RevenueEstimator.estimate_mobile_revenue(5, "us", base_type, platform=scope["platform"])
    assert plain["daily_revenue"] == raw["daily_revenue"]

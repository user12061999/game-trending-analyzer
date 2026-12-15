from datetime import timedelta

from app.analytics.prototype_report import prototype_report
from tests.conftest import make_record


def test_playtest_uses_only_selected_chart_and_reports_gaps(insert, today):
    insert([make_record('g', 1, today - timedelta(days=30)),
            make_record('g', 18, today - timedelta(days=29)),
            make_record('g', 2, today - timedelta(days=1), country='vn'),
            make_record('g', 7, today)])
    report = prototype_report('g', 'mobile_appstore', 'us', 'top_grossing', today)
    assert report['mode'] == 'prism'
    assert report['trend']['count'] == 2
    assert report['trend']['top10'] == 1
    assert report['trend']['last_move']['gain'] == 11
    assert report['trend']['last_move']['days'] == 29

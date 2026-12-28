"""Daily movement must be supported by both observations, including after a backfill."""

import csv
import io
from contextlib import closing

import pytest

from app.analytics.design_radar import design_radar
from app.analytics.report_generator import ReportGenerator
from app.analytics.research_picks import research_picks
from app.analytics.sensortower_intel import get_movers_matrix
from app.analytics.trend_analyzer import TrendAnalyzer
from app.database.db import get_db_connection
from app.services.chart_sources import import_android_csv, record_chart_run
from tests.conftest import days_ago, make_record


def test_legacy_gap_across_rankings_history_overview_and_export(insert, today):
    # Before calendar deltas, an old row could report +41 even after six days offline.
    insert([make_record('g', 44, days_ago(6)), dict(make_record('g', 3, today), rank_change_day=41)])
    analyzer = TrendAnalyzer()
    row, = analyzer.get_rankings()
    details = analyzer.get_game_details('g')
    for item in [row, details['game'], details['history'][-1]]:
        assert item['rank_change_day'] is None and item['rank_change_week'] is None
        assert item['rank_change_previous'] == 41
        assert item['previous_snapshot_date'] == days_ago(6).isoformat()
    overview = analyzer.get_market_overview()
    assert not overview['rising_games'] and not get_movers_matrix()['gainers']
    assert overview['chart_coverage']['comparable_entries'] == 0
    assert overview['chart_coverage']['latest_chart_date'] == today.isoformat()
    exported, = csv.DictReader(io.StringIO(ReportGenerator().export_to_csv()))
    assert exported['rank_change_day'] == '' and exported['rank_change_previous'] == '41'
    with closing(get_db_connection()) as db:
        assert db.execute('SELECT rank_change_day FROM snapshots WHERE rank=3').fetchone()[0] == 41


def test_zero_move_and_missing_comparison_are_distinct(insert, today):
    insert([make_record('g', 5, days_ago(1)), make_record('g', 5, today), make_record('other', 6, today)])
    analyzer = TrendAnalyzer()
    unchanged, missing = analyzer.get_rankings()
    assert unchanged['rank_change_day'] == 0
    assert missing['rank_change_day'] is None and missing['previous_snapshot_date'] is None
    assert analyzer.get_market_overview()['chart_coverage']['comparable_entries'] == 1


def test_duplicate_game_cannot_complete_a_chart_or_create_a_newcomer(temp_db, today):
    from app.crawlers.orchestrator import CrawlerOrchestrator

    rows = [make_record('duplicate', rank, today) for rank in (1, 2)]
    crawler = CrawlerOrchestrator.__new__(CrawlerOrchestrator)
    crawler._save_batch(rows, 'mobile_appstore', 'us', 'top_grossing', top_n=2)
    analyzer = TrendAnalyzer()
    saved, = analyzer.get_rankings()
    assert not saved['is_new_entry']
    assert not analyzer.get_market_overview()['chart_coverage']['usable_entries']
    assert not get_movers_matrix()['newcomers']


@pytest.mark.parametrize('age', [0, 1])
@pytest.mark.parametrize('status', ['failed', 'success'])
def test_known_failed_or_partial_chart_suppresses_signals(insert, today, age, status):
    rows = [make_record('target', 2, today), make_record('target', 32, days_ago(1))]
    insert(rows)
    record_chart_run([rows[age]], 'mobile_appstore', 'us', 'top_grossing', 50, status=status)
    analyzer = TrendAnalyzer()
    assert analyzer.get_rankings()[0]['rank_change_day'] is None
    assert not analyzer.get_market_overview()['rising_games']
    assert not get_movers_matrix()['gainers'] and not research_picks(today)['games']
    radar = design_radar(today)
    assert not radar['ideas']
    if not age:
        assert not radar['total'] and not analyzer.get_genre_distribution()


def test_late_android_csv_recomputes_rank_and_newcomer_flag(temp_db, today):
    def load(day, order):
        csv_data = 'snapshot_date,country,ranking_type,rank,game_id,title\n' + ''.join(
            f'{day},us,top_free,{rank},com.test.{game},{game}\n' for rank, game in enumerate(order, 1))
        args = (csv_data, 'Provider', 'https://example.com/chart', 2, True, True)
        preview = import_android_csv(*args)
        assert preview['valid']
        assert import_android_csv(*args, preview=False, expected_digest=preview['digest'])['status'] == 'imported'

    load(today, 'ab')
    analyzer = TrendAnalyzer()
    assert len(analyzer.get_market_overview()['new_entries']) == 2
    load(days_ago(1), 'ba')
    overview = analyzer.get_market_overview()
    assert not overview['new_entries']
    assert [(r['game_id'], r['rank_change_day']) for r in overview['rising_games']] == [('gp_com.test.a', 1)]
    assert get_movers_matrix()['losers'][0]['rank_change_day'] == -1
    load(days_ago(1), 'ab')
    assert not analyzer.get_market_overview()['rising_games']
    assert [r['rank_change_day'] for r in analyzer.get_rankings()] == [0, 0]

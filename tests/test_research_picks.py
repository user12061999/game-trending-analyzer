from datetime import timedelta

from app.analytics.research_picks import research_picks
from tests.conftest import make_record


def test_rising_markets_and_chart_scope(insert, today):
    insert([make_record('g', rank, today - timedelta(days=i), country=c)
            for c in ('us', 'vn') for i, rank in enumerate([2, 5, 9])] +
           [make_record('g', 1, today, country='jp', ranking_type='top_free'),
            make_record('g', 12, today - timedelta(days=1), country='jp', ranking_type='top_free')])
    result = research_picks(today, signal='multi')
    assert result['total'] == 1
    assert result['games'][0]['markets'] == ['us', 'vn']
    game = research_picks(today, 'vn', 'steady')['games'][0]
    assert game['streak'] == 2 and game['gain'] == 3
    assert research_picks(today, 'jp', 'multi')['total'] == 0


def test_gap_and_incomplete_chart_are_not_signals(insert, today):
    insert([make_record('g', 30, today - timedelta(days=2)),
            make_record('other', 8, today - timedelta(days=1)), make_record('g', 1, today)])
    assert research_picks(today)['total'] == 0


def test_entries_and_pages(insert, today):
    insert([make_record(str(i), i, today - timedelta(days=1)) for i in range(1, 51)] +
           [make_record('a', 3, today), make_record('b', 2, today)])
    assert research_picks(today, signal='entry', limit=1)['games'][0]['game_id'] == 'b'
    assert research_picks(today, offset=1)['games'][0]['game_id'] == 'a'
    assert research_picks(today, signal='surge')['total'] == 0


def test_early_excludes_recent_top10_and_discontinuous_growth(insert, today):
    histories = {'early': [11, 13, 16], 'return': [12, 15, 19, 9],
                 'gap': [14, 20, None, 31], 'slow': [23, 24, 25]}
    insert([make_record(game, rank, today - timedelta(days=i))
            for game, history in histories.items() for i, rank in enumerate(history) if rank] +
           [make_record(f'leader{i}', i, today) for i in range(1, 11)])
    result = research_picks(today, signal='early')
    assert result['total'] == 1
    game = result['games'][0]
    assert game['game_id'] == 'early' and game['gain_2d'] == 5
    assert game['top10_days'] == 1


def test_early_cross_market_spike_is_scoped_to_selected_chart(insert, today):
    insert([make_record('g', rank, today - timedelta(days=i), country=c)
            for c, ranks in [('vn', [20, 25]), ('us', [9, 10])] for i, rank in enumerate(ranks)])
    assert research_picks(today, 'vn', 'early')['games'][0]['markets'] == ['us', 'vn']
    assert research_picks(today, 'us', 'early')['total'] == 0

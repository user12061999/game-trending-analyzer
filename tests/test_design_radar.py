from datetime import timedelta

from app.analytics.design_radar import design_radar, game_dna
from app.analytics.segments import set_segments
from tests.conftest import make_record


def test_dna_prefers_saved_tags_and_preserves_unknown():
    game = {'title': 'Merge Bay', 'genre': 'Games'}
    assert game_dna(game, {})['mechanics'] == ['Merge']
    dna = game_dna(game, {'mechanics': ['Idle'], 'monetization': ['Ads']})
    assert dna['hypotheses'][0]['name'] == 'Idle'
    assert dna['monetization'] == ['Ads']
    assert game_dna({'title': 'Cloud', 'genre': 'Games'}, {})['hypotheses'] == []


def test_market_dedup_and_daily_idea_scope(insert, today):
    insert([make_record('a', rank, today - timedelta(days=i), country=c)
            for c, ranks in [('vn', [12, 20]), ('us', [10, 8])] for i, rank in enumerate(ranks)] +
           [make_record('b', 5, today, genre='Games'), make_record('c', 6, today, genre='Games'),
            make_record('d', 51, today)])
    set_segments('c', ['Puzzle', 'Idle'], [])
    r = design_radar(today)
    assert (r['total'], r['identified'], r['curated']) == (3, 2, 1)
    assert r['segments'][0]['count'] == 2
    assert r['segments'][0]['studios'] == 1
    assert r['segments'][0]['compared'] == 1
    assert len(r['ideas']) == 1 and r['ideas'][0]['source']['gain'] == 8
    assert design_radar(today, 'us')['ideas'] == []
    assert design_radar(today, 'vn', 'top_free')['total'] == 0


def test_missing_day_and_mismatched_charts_never_create_ideas(insert, today):
    insert([make_record('a', 40, today - timedelta(days=2)),
            make_record('a', 35, today - timedelta(days=1), ranking_type='top_free'),
            make_record('a', 4, today)])
    assert design_radar(today)['ideas'] == []


def test_review_queue_prefers_risers_and_drops_reviewed_games(insert, today):
    insert([make_record('a', 1, today, genre='Games'), make_record('b', 20, today, genre='Games'),
            make_record('b', 35, today - timedelta(days=1), genre='Games'),
            make_record('c', 2, today, genre='Games', country='vn'), make_record('d', 3, today)])
    result = design_radar(today, 'us')
    assert [g['game_id'] for g in result['unclassified']] == ['b', 'a']
    assert result['total'] == result['identified'] + len(result['unclassified'])
    set_segments('b', ['Merge'], [])
    assert [g['game_id'] for g in design_radar(today, 'us')['unclassified']] == ['a']

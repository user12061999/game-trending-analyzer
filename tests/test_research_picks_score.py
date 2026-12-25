from datetime import timedelta

from app.analytics.research_picks import research_picks
from tests.conftest import make_record


def test_opportunity_score_is_explainable(insert, today):
    insert([make_record('g', rank, today - timedelta(days=i), country='vn')
            for i, rank in enumerate([1, 20, 25, 30, 35, 40, 45])])
    result = research_picks(today, 'vn', 'steady', estimates={'mobile_appstore:g': 5})
    game = result['games'][0]
    assert game['opportunity_score'] == 85
    assert sum(game['score_breakdown'].values()) == game['opportunity_score']
    assert game['score_label'] == 'Ưu tiên thử ngay'


def test_score_favors_multiple_markets_without_claiming_probability(insert, today):
    insert([make_record('g', 20 + i * 3, today - timedelta(days=i), country=c)
            for c in ('us', 'vn') for i in range(3)] +
           [make_record('h', 19 + i * 3, today - timedelta(days=i), country='us') for i in range(3)])
    games = research_picks(today, signal='steady')['games']
    assert games[0]['game_id'] == 'g'
    assert 'probability' not in games[0]
    assert games[0]['score_label'] == 'Cần ước tính'
    plan = {'mobile_appstore:g': 20, 'mobile_appstore:h': 4}
    games = research_picks(today, capacity=4, estimates=plan)['games']
    assert [game['game_id'] for game in games] == ['h', 'g']
    assert games[1]['score_label'] == 'Cần giảm phạm vi'
    assert games[1]['score_breakdown']['prototype_fit'] == 5

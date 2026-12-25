from datetime import timedelta

from app.analytics.opportunity_radar import save_morning_report
from app.analytics.research_picks import research_picks
from app.analytics.segments import set_segments
from tests.conftest import make_record


def test_distinct_opportunities_before_pagination(insert, today):
    names = ['Merge', 'Merge', 'Idle', 'Puzzle', 'Runner', 'Shooter', 'Simulation']
    insert([make_record(str(i), i + 1 + 15*d, today-timedelta(days=d), title=name)
            for i, name in enumerate(names) for d in (0, 1)])
    result = research_picks(today, limit=1, include_opportunities=True)
    radar = result['opportunities']
    assert len(result['games']) == 1 and radar['eligible'] == 6
    assert len({c['mechanic'] for c in radar['items']}) == 5
    assert radar['items'][0]['mechanic'] == 'Merge'
    assert len(radar['items'][0]['references']) == 2
    assert 'Merge' in save_morning_report(today).read_text(encoding='utf-8-sig')
    assert not research_picks(today, 'vn', include_opportunities=True)['opportunities']['items']


def test_opportunity_scope_and_saved_labels(insert, today):
    insert([make_record('a', 5, today), make_record('a', 20, today-timedelta(days=1)),
            make_record('b', 10, today)])
    set_segments('a', ['Merge', 'Idle'], [])
    result = research_picks(today, mechanic='Merge', capacity=4, estimates={'mobile_appstore:a': 10},
                            include_opportunities=True)
    card, = result['opportunities']['items']
    assert card['mechanic'] == 'Merge' and card['count'] == 1
    assert 'một biến thể' in card['scope'] and card['references'][0]['effort'] == 10

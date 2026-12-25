from datetime import timedelta

from app.analytics.design_radar import design_radar
from app.analytics.research_picks import research_picks
from app.analytics.segments import set_segments
from app.analytics.sensortower_intel import get_publisher_portfolio
from fastapi.testclient import TestClient
from tests.conftest import make_record


def test_local_review_and_mechanic_filter(insert, today, monkeypatch):
    from app.main import app
    client = TestClient(app)
    def unexpected_call():
        raise AssertionError('Local classification must not load AI settings')

    monkeypatch.setattr('app.analytics.llm_client.deepseek_settings', unexpected_call)
    text = 'Ghép hai quả táo để hợp nhất chúng. Xem quảng cáo để nhận thưởng.'
    items = client.post('/api/intelligence/classify-gameplay', json={'text': text, 'mode': 'local'}).json()['suggestions']
    assert [s['label'] for s in items] == ['Merge', 'Ads']
    assert all(s['quote'] in text for s in items)
    insert([make_record(g, rank + i * 10, today - timedelta(days=i))
            for g, rank in [('a', 1), ('b', 2)] for i in (0, 1)])
    assert research_picks(today, mechanic='Puzzle')['total'] == 2
    set_segments('b', ['Merge', 'Idle'], ['Ads'])
    assert research_picks(today, mechanic='Puzzle')['total'] == 1
    result = client.post('/api/signals/research-picks', params={'target_date': today.isoformat(),
                         'mechanic': 'Merge', 'limit': 1}, json={'capacity': 3, 'estimates': {}}).json()
    assert result['total'] == 1
    game = result['games'][0]
    assert game['game_id'] == 'b' and game['basis'] == 'Nhãn đã lưu'


def test_weekly_change_requires_same_selected_chart(insert, today):
    week = today - timedelta(days=7)
    insert([make_record('a', 10, today), make_record('a', 15, week),
            make_record('b', 8, today), make_record('b', 30, week, country='vn'),
            make_record('c', 4, week)])
    segment = design_radar(today)['segments'][0]
    assert (segment['count'], segment['week_compared'], segment['week_rising']) == (2, 1, 1)
    assert {g['game_id']: g['week_gain'] for g in segment['members']} == {'a': 5, 'b': None}


def test_publisher_competition_counts_each_chart_once(insert, today):
    insert([make_record('a', 3, today), make_record('b', 7, today),
            make_record('a', 1, today, country='vn'),
            make_record('a', 2, today + timedelta(days=1)),
            dict(make_record('x', 2, today), developer='Peer'),
            dict(make_record('y', 5, today), developer='Peer'),
            dict(make_record('x', 4, today, country='vn'), developer='Peer'),
            dict(make_record('z', 1, today, ranking_type='top_free'), developer='Other'),
            dict(make_record('q', 8, today), developer='Unknown')])
    result = get_publisher_portfolio('Dev', today.isoformat())
    assert result['rivals'] == [dict(developer='Peer', shared=2, ahead=1, behind=1)]
    assert len(result['history']) == 1

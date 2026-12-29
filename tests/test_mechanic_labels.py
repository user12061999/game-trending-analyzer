"""Gameplay classification must stay traceable and separate from approved labels."""
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app.analytics.design_radar import DESIGNS, design_radar, game_dna
from app.analytics.gameplay_classifier import classify_gameplay, mechanic_labels
from app.analytics.research_picks import research_picks
from app.analytics.segments import CATALOG, get_segments, set_segments
from app.database.db import get_db_connection
from app.services import gameplay_scans
from tests.conftest import days_ago, make_record


@pytest.mark.parametrize('title, expected', [
    ('Xếp khối mỗi ngày', ['Block Puzzle']),
    ('Block\u00a0Blast！', ['Block Puzzle']),
    ('Water Sort Puzzle', ['Sort']),
    ('Word Search Puzzle', ['Word Puzzle']),
    ('カラフル３マッチパズル', ['Match-3']),
    ('サバイバルシューティング', ['Survival', 'Shooter']),
    ('협동 타워 디펜스', ['Tower Defense']),
    ('합성 게임', ['Merge']),
    ('오토 배틀러', ['Auto Battler']),
    ('방치형 RPG', ['Idle']),
    ('Đảo hoang · Battle Royale', ['Battle Royale']),
    ('Social Deduction', ['Social Deduction']),
    ('Solitaire', ['Solitaire']),
])
def test_chart_labels_have_verbatim_evidence(title, expected):
    dna = game_dna({'title': title, 'genre': 'Games'}, {})
    assert dna['origin'] == 'title'
    assert dna['mechanics'] == [h['name'] for h in dna['hypotheses']] == expected
    assert [e['label'] for e in dna['evidence']] == expected
    assert all(e['field'] == 'title' and e['quote'] in title for e in dna['evidence'])


def test_descriptions_and_chart_rules_share_the_catalog():
    assert set(CATALOG['mechanics']) == DESIGNS.keys()
    for text, expected in [('Phân loại màu để hoàn thành nhiệm vụ.', 'Sort'),
                           ('Fit the blocks into the grid to clear a row.', 'Block Puzzle'),
                           ('仲間と遊べる新しいワードウルフをお楽しみください。', 'Social Deduction'),
                           ('친구와 함께 즐길 수 있는 오토 배틀러입니다.', 'Auto Battler')]:
        item, = classify_gameplay(text, 'local')['suggestions']
        assert item['label'] == expected and item['quote'] in text


def test_false_positives_and_review_priority():
    for title in ['Puzzle Solver', 'Guide for Merge', 'Steam App 42', '60 FPS', '4X Speed', '나머지']:
        assert mechanic_labels({'title': title})['origin'] == 'unknown'
    for text in ['Không phải là trò chơi hay, không có bắn súng.',
                 'No in-app purchases. Play without any rewarded ads.',
                 'This is not a shooter or a game about fighting.',
                 '課金不要で毎日遊べます。ガチャはありません。',
                 '무료로 즐길 수 있어요. 인앱 구매가 없습니다.']:
        assert not classify_gameplay(text, 'local')['suggestions']
    game = {'title': 'Merge', 'genre': 'Puzzle'}
    assert mechanic_labels(game)['mechanics'] == ['Merge']
    reviewed = mechanic_labels(game, ['Sort', 'Idle'])
    assert reviewed['origin'] == 'curated' and reviewed['mechanics'] == ['Sort', 'Idle']
    assert not reviewed['evidence']


def test_curated_filter_is_applied_before_pagination_and_to_group_counts(insert, today):
    entries = [('a', 'Color Sort Puzzle', 'Games'), ('b', 'Cloud', 'Puzzle'),
               ('c', 'Cloud', 'Games'), ('d', 'Merge', 'Games')]
    insert([make_record(gid, rank + age * 15, days_ago(age), title=name, genre=genre)
            for rank, (gid, name, genre) in enumerate(entries, 1) for age in (0, 1)])
    set_segments('d', ['Sort'], ['Ads'])
    radar = design_radar(today)
    assert radar['origins'] == {'title': 1, 'genre': 1, 'curated': 1, 'unknown': 1}
    assert radar['segments'][0]['name'] == 'Sort'
    assert (radar['segments'][0]['count'], radar['segments'][0]['curated']) == (2, 1)
    strict = design_radar(today, curated_only=True)
    assert strict['origins'] == radar['origins']
    assert [g['game_id'] for g in strict['unclassified']] == ['c']
    assert [idea['source']['game_id'] for idea in strict['ideas']] == ['d']
    picks = research_picks(today, limit=1, include_opportunities=True, curated_only=True)
    assert picks['total'] == 1 and picks['games'][0]['game_id'] == 'd'
    group, = picks['opportunities']['items']
    assert group['count'] == group['curated'] == group['compared'] == 1
    assert group['share'] == 25 and group['mechanic'] == 'Sort'
    assert not research_picks(today, mechanic='Puzzle', curated_only=True)['games']
    assert not get_segments('a')['mechanics']


def test_profile_and_review_filters_follow_explicit_approval(insert, today):
    from app.main import app
    client = TestClient(app)
    insert([make_record('g', 1 + 10 * age, days_ago(age), title='Merge Island') for age in (0, 1)])
    params = {'target_date': today.isoformat(), 'curated_only': True}
    assert client.get('/api/game/g').json()['dna']['origin'] == 'title'
    assert not client.get('/api/signals/design-radar', params=params).json()['segments']
    assert not client.get('/api/signals/research-picks', params=params).json()['games']
    response = client.put('/api/intelligence/segments/g', json={'mechanics': ['Auto Battler']})
    assert response.is_success
    assert client.get('/api/game/g').json()['dna']['origin'] == 'curated'
    group, = client.get('/api/signals/design-radar', params=params).json()['segments']
    assert group['name'] == 'Auto Battler'
    result = client.post('/api/signals/research-picks', params={**params, 'include_opportunities': True}).json()
    assert result['opportunities']['items'][0]['mechanic'] == 'Auto Battler'


def test_cached_description_reclassified_locally_without_refresh_or_tag_writes(insert, today, monkeypatch):
    from app.main import app
    client = TestClient(app)
    insert([make_record('g', 1, today, genre='Games', country=c) for c in ['us', 'vn']])
    store = {'description': 'Play an auto battler with a new squad every day.', 'source_url': 'https://example.com'}
    old = gameplay_scans.save_scan('mobile_appstore', 'us', 'g', store, {'suggestions': []})
    with closing(get_db_connection()) as db, db:
        db.execute('UPDATE gameplay_scans SET version=?', (gameplay_scans.RULE_VERSION - 1,))
    monkeypatch.setattr('app.services.store_client.StoreClient.metadata', lambda *a: pytest.fail('store request'))
    monkeypatch.setattr('app.analytics.llm_client.deepseek_settings', lambda: pytest.fail('AI request'))
    profile = client.get('/api/game/g?country=us').json()
    scan = profile['gameplay_scan']
    assert scan['scanned_at'] == old['scanned_at'] and scan['suggestions'][0]['label'] == 'Auto Battler'
    assert profile['dna']['origin'] == 'unknown' and not get_segments('g')['mechanics']
    assert client.get('/api/game/g?country=vn').json()['gameplay_scan'] is None
    queue = client.get('/api/signals/design-radar', params={'target_date': today, 'country': 'us'}).json()
    summary = queue['unclassified'][0]['scan']
    assert 'description' not in summary and summary['suggestions'][0]['dimension'] == 'mechanics'
    assert client.post('/api/intelligence/gameplay-scan/g?platform=mobile_appstore&country=us').json() == scan
    monkeypatch.setattr(gameplay_scans, '_cutoff', lambda: '2999-01-01')
    assert client.get('/api/game/g?country=us').json()['gameplay_scan'] is None

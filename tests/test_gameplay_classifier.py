import pytest

from app.analytics import llm_client
from app.analytics.gameplay_classifier import classify_gameplay
from app.analytics.segments import get_segments
from app.routers.intelligence import store_description
from app.services.store_client import StoreClient
from tests.conftest import make_record


@pytest.mark.parametrize('text,label,level', [
    ('Adventure, action, strategy, puzzle - something for everyone.', 'Puzzle', 'Thấp'),
    ('毎日新しいパズルを解こう！難しいパズルに挑戦しよう。', 'Puzzle', 'Cao'),
    ('새로운 타워 디펜스에서 몰려오는 적을 막으세요.', 'Tower Defense', 'Vừa'),
    ('Ghép hai vật phẩm để tạo một món đồ mới.', 'Merge', 'Vừa'),
])
def test_local_evidence(text, label, level):
    item, = classify_gameplay(text, 'local')['suggestions']
    assert (item['label'], item['confidence']) == (label, level)
    assert item['quote'] in text and item['reason']


def test_scan_cache_per_market_and_expiry(insert, today, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services import gameplay_scans
    client = TestClient(app)
    insert([make_record('ios_123', 1, today, genre='Games', country=c) for c in ['us', 'vn']])
    calls = []

    def metadata(self, target):
        calls.append(target['country'])
        return {'description': 'Solve puzzles and explore the map.' if target['country'] == 'us'
                else 'Trò chơi vui nhộn cho tất cả mọi người.'}

    monkeypatch.setattr(StoreClient, 'metadata', metadata)
    monkeypatch.setattr(llm_client, 'deepseek_settings', lambda: pytest.fail('Unexpected AI'))
    path = '/api/intelligence/gameplay-scan/ios_123?platform=mobile_appstore&country='
    for country in ['us', 'vn']:
        data = client.post(path + country).json()
        assert bool(data['suggestions']) == (country == 'us')
        assert client.post(path + country).json() == data
        radar = client.get('/api/signals/design-radar', params={'target_date': today, 'country': country}).json()
        summary = radar['unclassified'][0]['scan']
        assert summary['scanned_at'] == data['scanned_at'] and 'description' not in summary
    assert calls == ['us', 'vn'] and not get_segments('ios_123')['mechanics']
    monkeypatch.setattr(gameplay_scans, '_cutoff', lambda: '2999-01-01')
    assert client.post(path + 'us').is_success
    assert calls == ['us', 'vn', 'us']


def test_suggestions_require_literal_evidence_and_do_not_save(insert, today, monkeypatch):
    insert([make_record('g', 1, today)])
    monkeypatch.setattr(llm_client, 'deepseek_settings', lambda: {'has_key': True, 'model': 'test'})
    calls = []

    def answer(prompt, model):
        calls.append(model)
        return {'suggestions': [None, {'label': [], 'quote': None},
                {'label': 'Merge', 'quote': 'Ghép hai hạt'}, {'label': 'Merge', 'quote': 'Ghép hai hạt'},
                {'label': 'Other', 'quote': 'Ghép hai hạt'}, {'label': 'IAP', 'quote': 'Mua vật phẩm'}]}

    monkeypatch.setattr(llm_client, 'generate_deepseek_json', answer)
    result = classify_gameplay('Ghép hai hạt giống để trồng cây mới.')
    assert calls == ['test']
    assert result['suggestions'] == [{'dimension': 'mechanics', 'label': 'Merge', 'quote': 'Ghép hai hạt'}]
    assert get_segments('g')['mechanics'] == []


def test_no_call_without_settings_or_sufficient_text(monkeypatch):
    monkeypatch.setattr(llm_client, 'deepseek_settings', lambda: {'has_key': False})
    monkeypatch.setattr(llm_client, 'generate_deepseek_json', lambda *_: pytest.fail('Unexpected call'))
    with pytest.raises(ValueError, match='20'):
        classify_gameplay('abc')
    with pytest.raises(ValueError, match='DeepSeek'):
        classify_gameplay('Tìm những vật phẩm trong căn phòng.')


def test_store_text_only_for_existing_market(insert, today, monkeypatch):
    from fastapi import HTTPException
    insert([make_record('ios_123', 1, today)])
    monkeypatch.setattr(StoreClient, '_json', lambda self, url: {'results': [{'description': 'a' * 7000}]})
    assert len(store_description('ios_123', 'mobile_appstore', 'us')['description']) == 5000
    with pytest.raises(HTTPException) as error:
        store_description('ios_123', 'mobile_appstore', 'vn')
    assert error.value.status_code == 404

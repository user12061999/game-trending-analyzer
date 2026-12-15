from datetime import timedelta

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import make_record


def test_research_note_history_and_scope(insert, today):
    insert([make_record('g', 1, today), make_record('g', 4, today, country='vn')])
    client = TestClient(app)
    path = '/api/intelligence/notes/g'
    scope = dict(platform='mobile_appstore', country='us')
    yesterday = (today - timedelta(days=1)).isoformat()
    note = dict(topic='marketing', observed_on=yesterday, focus='Video', observation='Merge',
                source_url='https://example.com/ad', hypothesis='Try shorter intro')
    assert client.post(path, params=scope, json=note).status_code == 201
    design = {**note, 'topic': 'design', 'observed_on': today.isoformat(), 'source_url': None}
    assert client.post(path, params=scope, json=design).status_code == 201
    assert client.post(path, params=scope, json={**design, 'observation': 'Updated'}).status_code == 201
    rows = client.get(path, params=scope).json()
    assert [row['topic'] for row in rows] == ['design', 'design', 'marketing']
    assert rows[0]['observation'] == 'Updated'
    assert client.get(path, params={**scope, 'target_date': yesterday}).json() == rows[-1:]
    assert client.get(path, params={**scope, 'country': 'vn'}).json() == []
    assert client.post(path, params={**scope, 'country': 'jp'}, json=note).status_code == 404
    for change in [{'source_url': 'ftp://example.com'}, {'focus': '  '},
                   {'observed_on': (today + timedelta(days=1)).isoformat()}]:
        assert client.post(path, params=scope, json={**note, **change}).status_code == 422

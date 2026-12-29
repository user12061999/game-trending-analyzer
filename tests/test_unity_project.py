"""An offline Unity export is bound to the saved idea and one plan event."""
from datetime import timedelta
from io import BytesIO
import json
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from app.analytics.segments import set_segments
from app.analytics.unity_project import CSV_HEADER, FILES
from tests.conftest import make_record

URL = '/api/intelligence/ideas'


@pytest.fixture()
def saved(insert, today):
    from app.main import app
    client = TestClient(app)
    insert([make_record('game', 1 + age * 12, today - timedelta(days=age), title='A game') for age in (0, 1)])

    def create(name='Merge', capacity=5):
        set_segments('game', [name], [])
        plan = dict(capacity=capacity)
        params = dict(target_date=today.isoformat(), mechanic=name)
        radar = client.post('/api/signals/research-picks', params=dict(**params, include_opportunities=True), json=plan)
        card, = radar.json()['opportunities']['items']
        created = client.post(URL, json=dict(**params, plan=plan, single_mechanic=True, displayed=card)).json()['idea']
        return client, f"{URL}/{created['id']}", card
    return create


def choose(client, url, card, **overrides):
    payload = dict(kind='prototype', hypothesis=card['experiment'], effort=4, direction='lte', target=4,
                   version=client.get(url).json()['version'], metric=card['metric'])
    response = client.post(url + '/events', json={**payload, **overrides})
    assert response.status_code == 200, response.text
    return response.json()


def inspect_zip(client, url, query=''):
    doc = client.get(url + '/gdd' + query).json()
    response = client.get(url + '/unity' + query)
    assert response.status_code == 200 and response.headers['content-type'] == 'application/zip'
    name = response.headers['content-disposition'].split('"')[1]
    root = name.removesuffix('.zip') + '/'
    with ZipFile(BytesIO(response.content)) as z:
        assert z.testzip() is None and name.endswith('.zip')
        assert set(z.namelist()) == {root + path for path in (*FILES, 'Assets/Trial.json', 'GDD.md')}
        assert z.read(root + 'GDD.md').decode() == doc['markdown']
        assert json.loads(z.read(root + 'Assets/Trial.json')) == doc['unity']
        assert all(b'Injected' not in z.read(path) for path in z.namelist() if path.endswith('.cs'))
        assert b'2022.3.62f3' in z.read(root + 'ProjectSettings/ProjectVersion.txt')
        assert all('UnityWebRequest' not in z.read(path).decode() for path in z.namelist() if path.endswith('.cs'))
    return doc


@pytest.mark.parametrize('name', ['Merge', 'Sort', 'Block Puzzle'])
def test_draft_and_historical_exports_use_only_saved_scope(saved, name):
    client, url, card = saved(name, 8)
    draft = inspect_zip(client, url)['unity']
    assert draft['mechanic'] == name and draft['planVersion'] == 0 and not draft['matchesMetric']
    assert draft['levels'] == 3 and len(draft['variants']) == 2
    set_segments('game', ['Shooter'], [])
    choose(client, url, card, hypothesis='Injected "/../Main.cs\n## header', effort=2)
    choose(client, url, card, effort=7, metric='Elapsed time')
    earlier = inspect_zip(client, url, '?plan_version=1')
    assert 'Injected' in earlier['markdown'] and 'Elapsed time' not in earlier['markdown']
    assert len(earlier['unity']['variants']) == 1 and earlier['unity']['matchesMetric']
    assert earlier['unity']['levels'] == 1 and earlier['unity']['criterion'].endswith('≤ 4')
    latest = inspect_zip(client, url)
    assert 'Injected' not in latest['markdown'] and not latest['unity']['matchesMetric']
    assert latest['unity']['levels'] == 3 and latest['unity']['planVersion'] == 2
    assert client.get(url + '/unity?version=0').status_code == 409
    assert client.get(url + '/unity?revision=1').status_code == 409
    assert client.get(url + '/unity?plan_version=4').status_code == 404
    assert client.get(url).json()['version'] == 2


def test_no_fallback_to_unrelated_game(saved):
    client, url, _ = saved('Shooter')
    assert client.get(url + '/gdd').json()['unity'] is None
    assert client.get(url + '/unity').status_code == 422
    assert client.get(URL + '/999/unity').status_code == 404


def row(uid, *, idea=1, version=1, name='Merge', variant='A', level=1, status='complete', turns=4, value=4):
    return f'{uid:032x},{idea},{version},{name},{variant},{level},{status},{turns},{value},1.25'


def upload(*rows, version=1, plan=1, save=False):
    return dict(content='\ufeff' + ','.join(CSV_HEADER) + '\r\n' + '\r\n'.join(rows) + '\r\n',
                version=version, plan_version=plan, save=save)


def test_csv_preview_atomic_import_and_overlap(saved):
    client, url, card = saved('Merge', 8)
    idea = choose(client, url, card, effort=7)
    path = url + '/unity/results'
    body = upload(row(1, turns=3, value=3), row(2, turns=5, value=5), row(3, variant='B', turns=8, value=8),
                  row(4, status='aborted'), row(5, level=2))
    report = client.post(path, json=body).json()
    assert report['aborted'] == 1 and report['skipped'] == 0
    assert [(r['variant'], r['runs'], r['value'], r['met']) for r in report['items']] == [
        ('A · Màn 1', 2, 4, True), ('A · Màn 2', 1, 4, True), ('B · Màn 1', 1, 8, False)]
    assert client.get(url).json() == idea
    updated = client.post(path, json=dict(body, save=True)).json()
    assert updated['version'] == 4 and updated['stage'] == 'playtest'
    assert updated['rounds'][0]['runs'] == 4 and updated['rounds'][0]['met']
    assert 'unity_runs' not in str(updated) and updated == client.get(url).json()
    assert client.post(path, json=dict(body, save=True)).status_code == 409
    assert client.post(path, json=dict(body, version=4)).json() == dict(items=[], skipped=4, aborted=1)
    assert client.post(path, json=dict(body, version=4, save=True)).status_code == 409
    appended = client.post(path, json=upload(row(1), row(6), version=4, save=True)).json()
    assert appended['rounds'][0]['runs'] == 5
    assert client.get(URL + '/performance').json()['total']['tested'] == 1
    client.post(url + '/events', json=dict(kind='stop', reason='done', version=5)).raise_for_status()
    assert client.post(path, json=upload(row(7), version=6, save=True)).status_code == 409
    choose(client, url, card)
    assert client.post(path, json=upload(row(7), version=7, save=True)).status_code == 409
    assert client.post(path, json=upload(row(7), version=7, plan=7, save=True)).status_code == 422


def test_invalid_rows_do_not_partially_save_and_custom_metric_is_manual(saved):
    client, url, card = saved()
    path = url + '/unity/results'
    assert client.post(path, json=upload(row(1), version=0)).status_code == 409
    idea = choose(client, url, card, effort=6)
    for bad in [row(1), row(2, version=2), row(2, name='Sort'), row(2, idea=99), row(2, variant='B'),
                row(2, level=2), row(2, status='lost'), row(2, value='NaN'), row(2, value=3), 'malformed', '"broken']:
        assert client.post(path, json=upload(row(1), bad, save=True)).status_code == 422
    assert client.post(path, json=upload(row(1, status='aborted'), save=True)).status_code == 409
    assert client.get(url).json() == idea
    choose(client, url, card, metric='Completion (%)')
    assert client.post(path, json=upload(row(1, version=2), version=2, plan=2, save=True)).status_code == 422


@pytest.mark.parametrize('name', ['Sort', 'Block Puzzle'])
def test_zero_is_a_valid_measurement(saved, name):
    client, url, card = saved(name)
    choose(client, url, card, target=0, direction='gte')
    saved = client.post(url + '/unity/results', json=upload(row(1, name=name, value=0), save=True)).json()
    assert saved['history'][-1]['value'] == 0 and saved['history'][-1]['met'] is True

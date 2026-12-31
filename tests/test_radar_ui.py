"""The dashboard, the saved observation and the downloaded Radar share dated evidence."""
from datetime import timedelta
import json
import shutil
import subprocess
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import pytest

from app.analytics.opportunity_radar import daily_brief
from app.config import BASE_DIR
from tests.conftest import make_record


def _node(script, data=None):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js is needed to execute Radar browser logic')
    prelude = r'''
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const ctx = vm.createContext({console, URLSearchParams, Blob, window: {addEventListener() {}}});
const load = name => vm.runInContext(fs.readFileSync('app/static/js/' + name + '.js', 'utf8'), ctx);
load('core');
load('opportunity-radar');
'''
    result = subprocess.run([node, '-e', prelude + script], cwd=BASE_DIR, capture_output=True,
                            input=json.dumps(data), text=True, encoding='utf-8', timeout=15)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_radar_download_is_disabled_until_first_response():
    soup = BeautifulSoup((BASE_DIR / 'app/templates/index.html').read_text(encoding='utf-8'), 'html.parser')
    button, = soup.select('#downloadRadarBrief')
    assert button.has_attr('disabled') and button.find_parent(id='opportunityRadar')
    scripts = [urlsplit(tag['src']).path for tag in soup.select('script[src]')]
    radar = scripts.index('/static/js/opportunity-radar.js')
    assert scripts.index('/static/js/core.js') < radar < scripts.index('/static/js/init.js')


def test_filtered_radar_renders_group_and_reference_separately(insert, today):
    from app.main import app

    title = 'Merge <em>đảo mây</em> & rain'
    insert([make_record('a', rank, today - timedelta(days=age), title=title)
            for age, rank in [(7, 2), (6, 21), (1, 18), (0, 4)]] +
           [make_record('b', 5 + age, today - timedelta(days=age), title='Merge') for age in (0, 1)] +
           [make_record('other', 3, today, title='Sort')])
    client = TestClient(app)
    filters = dict(country='us', signal='surge', mechanic='Merge')
    params = dict(target_date=today.isoformat(), **filters)
    url = '/api/signals/research-picks'
    assert 'radar_brief' not in client.get(url, params=params).json()
    data = client.post(url, params=dict(params, include_opportunities=True), json={'capacity': 2}).json()
    assert data['radar_brief'] == daily_brief(data['opportunities'], **filters)
    card, = data['opportunities']['items']
    html = _node('''
console.log(ctx.radarComparisonHtml([input]) + ctx.radarEvidenceHtml(input) + ctx.radarPlanHtml(input));
''', card)
    soup = BeautifulSoup(html, 'html.parser')
    text = soup.get_text(' ', strip=True)
    assert title in text and not soup.select('em')
    assert '2/2' in text and '0/1' in text and '2/3 game' in text
    assert '1 game khớp bộ lọc' in text and '3/7' in text
    assert 'Tăng 14 bậc' in text and 'Giảm 2 bậc sau 7 ngày' in text
    assert 'Chưa đủ dữ liệu đánh giá cạnh tranh' in text
    cells = soup.select('[data-radar-evidence] ol li')
    assert [cell.b.text for cell in cells] == ['2', '21', '—', '—', '—', '—', '18', '4']
    assert [cell['aria-label'].split()[0] for cell in cells] == card['rank_dates']
    plan = card['five_day_plan']
    assert all(step['task'] in text for step in plan['days'])
    assert plan['measurement'] in text and 'Chỉ thử bản A' in text


def test_daily_download_keeps_current_filters_and_discards_superseded_responses():
    _node(r'''
const elements = new Map(), requests = [], downloads = [], revoked = [];
const byId = id => {
  if (!elements.has(id)) elements.set(id, {value:'', checked:false, querySelector:()=>null, replaceChildren() {}});
  return elements.get(id);
};
let file;
ctx.document = {getElementById:byId, createElement:tag => {
  assert.equal(tag, 'a');
  return {click() { downloads.push(this.download); }};
}};
ctx.URL = {createObjectURL(blob) { file = blob; return 'blob:radar'; }, revokeObjectURL:url=>revoked.push(url)};
ctx.setTimeout = fn => fn();
ctx.fetch = () => new Promise(resolve=>requests.push(resolve));
load('market');
const button = byId('downloadRadarBrief'), status = byId('opportunityStatus');
const date = byId('targetDate').value = '2026-12-31';
const response = (brief, extra={}) => ({ok:true, json:async()=>({games:[], days:[], total:0,
  opportunities:{items:[], total:0, date, ...extra}, radar_brief:brief})});
(async()=>{
  const first = ctx.loadResearchPicks();
  assert.equal(button.disabled, true);
  byId('pickCountry').value = 'vn';
  const second = ctx.loadResearchPicks();
  const brief = 'Việt Nam · Thiếu bảng ngày 2026-12-30.\n';
  requests[1](response(brief, {total:3, missing_previous:'2026-12-30'}));
  await second;
  requests[0](response('Previous filters'));
  await first;
  assert.match(status.textContent, /2026-12-30/);
  assert.equal(button.disabled, false);
  button.onclick();
  assert.deepEqual(downloads, ['radar-2026-12-31.txt']);
  assert.equal(requests.length, 2);
  assert.match(file.type, /^text\/plain/);
  assert.deepEqual(Buffer.from(await file.arrayBuffer()), Buffer.from('\uFEFF' + brief));
  assert.deepEqual(revoked, ['blob:radar']);

  byId('curatedOnly').checked = true;
  button.onclick(); // A field can change before its change listener has fired.
  assert.equal(downloads.length, 1);
  assert.equal(button.disabled, true);
  requests[2]({ok:false, status:503});
  await new Promise(setImmediate);
  assert.match(status.textContent, /Không tải được Radar/);
  assert.equal(button.disabled, true);
  const retry = ctx.loadResearchPicks();
  requests[3](response('Chưa có bảng xếp hạng.'));
  await retry;
  assert.match(status.textContent, /Chưa có bảng xếp hạng/);
  assert.equal(button.disabled, false);

  // A filter may change while a response is in flight, before another request has started.
  const pending = ctx.loadResearchPicks();
  byId('pickSignal').value = 'surge';
  requests[4](response('Mọi tín hiệu'));
  await pending;
  button.onclick();
  assert.equal(downloads.length, 1, 'The old brief must not be downloaded under the new filter');
  assert.equal(button.disabled, true);
  requests[5](response('Tăng mạnh'));
  await new Promise(setImmediate);
  button.onclick();
  assert.equal(downloads.length, 2);
  assert.equal(await file.text(), 'Tăng mạnh');
})().catch(error=>{ console.error(error); process.exitCode = 1; });
''')

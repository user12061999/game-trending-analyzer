"""Weekly PDF controls keep downloads tied to the report the user has loaded."""

import shutil
import subprocess

from bs4 import BeautifulSoup
import pytest

from app.config import BASE_DIR


def test_weekly_pdf_control_starts_hidden_and_disabled():
    soup = BeautifulSoup((BASE_DIR / 'app/templates/index.html').read_text(encoding='utf-8'), 'html.parser')
    buttons = soup.find_all(id='downloadWeeklyPdf')
    assert len(buttons) == 1
    button = buttons[0]
    assert button.has_attr('hidden') and button.has_attr('disabled')
    assert button['onclick'] == 'downloadWeeklyReportPdf()'
    assert button.get_text() == 'Tải PDF tuần'


def test_weekly_pdf_download_handles_loading_errors_and_changed_report():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js is needed to execute browser download logic')
    script = r'''
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const elements = new Map();
const anchors = [], revoked = [], notices = [], requests = [];
const pending = [];
const document = {
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, {value: '', textContent: '', innerHTML: '', hidden: false, disabled: false,
      classList: {toggle() {}}});
    return elements.get(id);
  },
  createElement(tag) {
    assert.equal(tag, 'a');
    const anchor = {click() { anchors.push({href: this.href, download: this.download}); }, remove() {this.removed = true;}};
    return anchor;
  },
  body: {appendChild() {}}
};
const context = {document, console, encodeURIComponent, reportRequestId: 0, currentWeeklyReport: null,
  weeklyPdfRequestId: 0, currentRawReport: '',
  escHtml: text => text,
  showToast: message => notices.push(message),
  URL: {createObjectURL: () => 'blob:weekly-report', revokeObjectURL: url => revoked.push(url)},
  setTimeout: callback => callback(),
  fetch(url) { requests.push(url); return pending.shift()(url); },
  prototypeWeek: {render() {}, download() {}}, radarFilters: () => '', prototypePlan: {}};
vm.createContext(context);
const source = fs.readFileSync('app/static/js/market.js', 'utf8');
vm.runInContext(source.slice(source.indexOf('async function loadMarketReport()'),
  source.indexOf('async function copyReportMarkdown()')), context);
const element = id => document.getElementById(id);
const pdf = element('downloadWeeklyPdf');
const reportResponse = (target = '2026-12-30') => ({ok: true, json: async () => ({markdown: '# Tuần', target_date: target})});
const pdfResponse = (type = 'application/pdf') => ({ok: true, headers: {get: () => type}, blob: async () => ({})});
const deferred = () => { let resolve; const promise = new Promise(done => resolve = done); return {promise, resolve}; };

(async () => {
  element('reportPeriod').value = 'weekly';
  element('targetDate').value = '2026-12-30';
  const report = deferred();
  pending.push(() => report.promise);
  const loading = context.loadMarketReport();
  assert.equal(pdf.hidden, false);
  assert.equal(pdf.disabled, true);
  report.resolve(reportResponse('2026-12-24'));
  await loading;
  assert.equal(pdf.disabled, false);

  const download = deferred();
  pending.push(() => download.promise);
  const downloading = context.downloadWeeklyReportPdf();
  const requestCount = requests.length;
  assert.equal(pdf.disabled, true);
  await context.downloadWeeklyReportPdf();
  assert.equal(requests.length, requestCount); // Double-click does not send twice.
  assert.equal(requests.at(-1), '/api/report/weekly.pdf?target_date=2026-12-24');
  download.resolve(pdfResponse());
  await downloading;
  assert.equal(anchors.length, 1);
  assert.equal(anchors[0].download, 'game_market_weekly_2026-12-24.pdf');
  assert.deepEqual(revoked, ['blob:weekly-report']);
  assert.equal(pdf.disabled, false);

  pending.push(async () => pdfResponse('application/json'));
  await context.downloadWeeklyReportPdf();
  assert.equal(anchors.length, 1);
  assert.match(notices.at(-1), /Không tải được PDF tuần/);
  assert.equal(pdf.disabled, false);

  const staleDownload = deferred();
  pending.push(() => staleDownload.promise);
  const stale = context.downloadWeeklyReportPdf();
  element('targetDate').value = '2026-12-29';
  const nextReport = deferred();
  pending.push(() => nextReport.promise);
  const nextLoading = context.loadMarketReport();
  staleDownload.resolve(pdfResponse());
  await stale;
  assert.equal(anchors.length, 1); // A response for a former report is discarded.
  assert.equal(pdf.disabled, true); // Former request cannot enable a loading report.
  nextReport.resolve(reportResponse('2026-12-29'));
  await nextLoading;
  assert.equal(pdf.disabled, false);

  const changedDate = deferred();
  pending.push(() => changedDate.promise);
  const changed = context.downloadWeeklyReportPdf();
  element('targetDate').value = '2026-12-28'; // Guard even before a change listener runs.
  changedDate.resolve(pdfResponse());
  await changed;
  assert.equal(anchors.length, 1);
  assert.equal(pdf.disabled, true);

  element('reportPeriod').value = 'daily';
  pending.push(async () => reportResponse());
  await context.loadMarketReport();
  assert.equal(pdf.hidden, true);
  assert.equal(pdf.disabled, true);
  assert.equal(element('downloadPrototypeWeek').hidden, true);

  element('reportPeriod').value = 'weekly';
  pending.push(async () => ({ok: false, status: 422}));
  await context.loadMarketReport();
  assert.equal(pdf.disabled, true);
  assert.match(element('reportContent').textContent, /Không tạo được báo cáo/);

  element('reportPeriod').value = 'prototypes';
  pending.push(async () => reportResponse());
  await context.loadMarketReport();
  assert.equal(pdf.hidden, true);
  assert.equal(pdf.disabled, true);
  assert.equal(element('downloadPrototypeWeek').hidden, false);
  assert.equal(element('downloadPrototypeWeek').disabled, false);
})().catch(error => { console.error(error); process.exitCode = 1; });
'''
    result = subprocess.run([node, '-e', script], cwd=BASE_DIR, capture_output=True, text=True,
                            encoding='utf-8', timeout=15)
    assert result.returncode == 0, result.stderr

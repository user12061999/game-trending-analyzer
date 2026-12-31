"""Health rendering distinguishes unknown legacy coverage from missing observations."""

import shutil
import subprocess

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
import pytest

from app.config import BASE_DIR


def test_coverage_audit_controls_are_present_once_in_health_panel(temp_db):
    from app.main import app

    # Do not enter lifespan: rendering must not schedule crawls or notifications.
    response = TestClient(app).get("/")
    assert response.status_code == 200
    soup = BeautifulSoup(response.text, "html.parser")
    panel = soup.find(id="dataHealthBadge").parent.parent
    for element_id in ("coverageAuditSummary", "coverageAuditDaily", "coverageAuditSources",
                       "coverageAuditLimitations", "crawlSourceRetrySchedule"):
        assert len(soup.find_all(id=element_id)) == 1
        assert panel.find(id=element_id) is not None
    assert panel.find(id="coverageAuditDaily").find_parent("details") is not None
    assert panel.find(id="coverageAuditSources").find_parent("details") is not None


def test_health_rendering_preserves_unknown_history_samples_and_escapes_source_strings():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is needed to execute browser rendering logic")
    script = r'''
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const elements = new Map();
const document = {getElementById(id) {
  if (!elements.has(id)) elements.set(id, {innerHTML: '', textContent: '', className: '', disabled: false, addEventListener() {}});
  return elements.get(id);
}};
const context = {document, console};
vm.createContext(context);
const core = fs.readFileSync('app/static/js/core.js', 'utf8');
vm.runInContext(core.slice(core.indexOf('function escHtml'), core.indexOf('// Debounce helper')), context);
vm.runInContext(fs.readFileSync('app/static/js/signals.js', 'utf8'), context);
const html = id => document.getElementById(id).innerHTML;
const poison = '<img src=x onerror=alert(1)>';
context.renderCrawlCoverage({coverage: {date: '2026-12-30', complete: 1, expected: 2, pending: 1, sources: [
  {platform: 'mobile_appstore', country: 'us', ranking_type: 'top_free', key: poison, status: 'missing', reason: 'unverified_completeness', observed_items_count: 47, recorded_items_count: null, top_n: 50, error: poison},
  {platform: 'mobile_googleplay', country: 'us', ranking_type: 'search_free', key: 'gp-search', status: 'complete', reason: 'sample_collected', observed_items_count: 3, recorded_items_count: 3, top_n: 30}
]}, next_source_retry: '2026-12-30T08:30:00', is_crawling: false});
assert.match(html('crawlSourceCoverage'), /Có snapshot; chưa xác nhận độ đầy đủ/);
assert.ok(html('crawlSourceCoverage').includes('Đã lưu 47/50 game'));
assert.match(html('crawlSourceCoverage'), /nhật ký xác nhận: chưa có/);
assert.match(html('crawlSourceCoverage'), /Đã thu mẫu khám phá/);
assert.ok(html('crawlSourceCoverage').includes('Đã lưu 3 game mẫu (giới hạn 30)'));
assert.ok(!html('crawlSourceCoverage').includes('3/30'));
assert.ok(!html('crawlSourceCoverage').includes('Chưa crawl'));
assert.ok(!html('crawlSourceCoverage').includes(poison));
assert.match(html('crawlSourceCoverage'), /&lt;img/);
assert.match(document.getElementById('crawlSourceRetrySchedule').textContent, /2026-12-30T08:30:00/);
context.renderCrawlCoverage({coverage: {pending: 0, sources: []}, next_source_retry: null});
assert.match(document.getElementById('crawlSourceRetrySchedule').textContent, /chưa có lịch/);
assert.equal(document.getElementById('retryMissingCrawlButton').disabled, true);

context.renderDataHealth({overall_status: 'degraded', generated_at: '2026-12-30T08:00:00', sources_ok: 1, sources_unverified: 1,
  expected_charts: 1, days_with_data_30d: 1, days_with_complete_charts_30d: 0,
  daily_coverage: [{date: poison, records: 47, complete_charts: 0, is_current_day: true}],
  sources: [{platform: poison, country: 'us', ranking_type: 'top_free', rank_source: 'official_chart', status: 'unverified',
    coverage_reason: 'unverified_completeness', configured: false, observed_items_count: 47, recorded_items_count: null, last_error: poison}],
  coverage_audit: {start: '2026-12-01', end: '2026-12-30', days: 30, expected_charts: 1, expected_samples: 1,
    expected_ranked_chart_days: 30, ranked_chart_days: {complete: 0, unverified: 1, missing: 29},
    days_with_any_snapshot: 1, days_without_any_snapshot: 29, days_with_unverified_charts: 1, missing_snapshot_dates: [poison],
    daily: [{date: poison, records: 47, complete_charts: 0, unverified_charts: 1, samples_collected: 1, is_current_day: true}],
    sources: [{platform: poison, country: 'us', ranking_type: 'top_free', source_name: poison, counts: {unverified: 1, missing: 29},
      days_with_snapshots: 1, last_observed_date: poison, last_complete_date: null}], limitations: [poison, 'Hôm nay đang diễn ra.']}
});
assert.match(html('dataHealthTable'), /Chưa kiểm chứng đủ/);
assert.match(html('dataHealthTable'), /Ngoài cấu hình hiện tại/);
assert.match(html('dataHealthTable'), /Lưu 47/);
assert.match(html('dataHealthKpis'), /Nguồn thiếu bằng chứng/);
assert.match(html('coverageAuditSummary'), /không suy ra là chưa crawl/);
assert.match(html('coverageAuditDaily'), /đang diễn ra/);
assert.match(html('coverageAuditSources'), /Chưa xác nhận/);
for (const id of ['dataHealthTable', 'dataHealthCoverage', 'coverageAuditSummary', 'coverageAuditDaily', 'coverageAuditSources', 'coverageAuditLimitations']) {
  assert.ok(!html(id).includes(poison), id);
  assert.ok(html(id).includes('&lt;img'), id);
}
assert.ok(!html('dataHealthCoverage').includes('bg-emerald'));
context.renderCoverageAudit(null);
assert.equal(html('coverageAuditDaily'), '');
assert.match(document.getElementById('coverageAuditSummary').textContent, /Chưa tải được/);
'''
    result = subprocess.run([node, "-e", script], cwd=BASE_DIR, capture_output=True, text=True,
                            encoding="utf-8", timeout=15)
    assert result.returncode == 0, result.stderr

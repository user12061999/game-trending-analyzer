/* Market signals tab: data health, sustained breakouts, genre trends */
// ==========================================
// MARKET SIGNALS: data health, sustained breakouts, genre trends
// ==========================================
let genreTrendsChartInstance = null;
let crawlCoverageTimer = null;
let signalsRequest = 0;

for (const id of ['targetDate', 'signalsPlatform', 'signalsCountry', 'signalsWindow']) {
  document.getElementById(id)?.addEventListener('change', () => {
    if (currentTabId === 'signals') loadMarketSignals();
  });
}

async function loadMarketSignals() {
  const request = ++signalsRequest;
  clearTimeout(crawlCoverageTimer);
  const platform = document.getElementById('signalsPlatform')?.value || 'all';
  const country = document.getElementById('signalsCountry')?.value || 'all';
  const windowDays = document.getElementById('signalsWindow')?.value || '7';
  const target = document.getElementById('targetDate')?.value;
  const qs = new URLSearchParams({platform, country});
  if (target) qs.set('target_date', target);
  try {
    const [health, breakouts, genres, crawl] = await Promise.all([
      fetch('/api/signals/data-health').then(r => r.json()),
      fetch(`/api/signals/sustained-breakouts?${qs}&window_days=${windowDays}`).then(r => r.json()),
      fetch(`/api/signals/genre-trends?${qs}`).then(r => r.json()),
      fetch('/api/crawl/status').then(r => r.json())
    ]);
    if (request !== signalsRequest) return;
    renderDataHealth(health);
    renderSustainedBreakouts(breakouts, target);
    renderGenreTrends(genres);
    renderCrawlCoverage(crawl);
    if (crawl.is_crawling && currentTabId === 'signals') crawlCoverageTimer = setTimeout(loadMarketSignals, 5000);
  } catch (e) {
    if (request !== signalsRequest) return;
    console.error('Error loading market signals:', e);
    showToast('Không tải được tín hiệu thị trường');
  }
  lucide.createIcons();
}

function renderCrawlCoverage(data) {
  const coverage = data.coverage || {};
  document.getElementById('crawlCoverageSummary').textContent = `${coverage.date || ''}: ${healthCount(coverage.complete)}/${healthCount(coverage.expected)} nguồn đáp ứng yêu cầu · ${healthCount(coverage.pending)} nguồn cần đối chiếu/cập nhật${data.is_crawling ? ' · Đang crawl...' : ''}`;
  document.getElementById('crawlSourceRetrySchedule').textContent = data.next_source_retry
    ? `Lần kiểm tra nguồn kế tiếp trên server: ${data.next_source_retry}. Lịch này hoạt động khi server đang mở.`
    : 'Server chưa có lịch kiểm tra nguồn kế tiếp đang hoạt động. Có thể thử lại thủ công; tác vụ Windows có lịch riêng.';
  document.getElementById('retryMissingCrawlButton').disabled = data.is_crawling || !coverage.pending;
  document.getElementById('crawlSourceCoverage').innerHTML = (coverage.sources || []).map(s => {
    const sample = signalsIsDiscovery(s);
    const observed = healthCount(s.observed_items_count);
    const recorded = s.recorded_items_count == null ? 'chưa có' : healthCount(s.recorded_items_count);
    const count = sample ? `Đã lưu ${observed} game mẫu (giới hạn ${healthCount(s.top_n)})` : `Đã lưu ${observed}/${healthCount(s.top_n)} game`;
    const status = s.status === 'complete' ? (sample ? 'Đã thu mẫu khám phá' : 'Đã xác nhận đủ bảng')
      : s.reason === 'unverified_completeness' ? (sample ? 'Có mẫu; thiếu xác nhận lần thu' : 'Có snapshot; chưa xác nhận độ đầy đủ')
      : ({missing: 'Thiếu bằng chứng khớp nguồn', failed: 'Lỗi nguồn', partial: 'Cần đối chiếu dữ liệu', unverified: 'Chưa kiểm chứng độ đầy đủ'}[s.status] || s.status);
    return `<div class="flex flex-wrap gap-2 items-center justify-between border-b border-slate-800 py-2">
      <div><span>${escHtml(s.platform)} / ${escHtml(s.country)} / ${escHtml(s.ranking_type)}</span>
        <p class="text-slate-400">${sample ? 'Mẫu khám phá, không phải BXH' : 'Bảng xếp hạng'} · ${escHtml(count)} · nhật ký xác nhận: ${escHtml(recorded)} game</p>
        <p class="${s.status === 'complete' ? 'text-emerald-300' : 'text-amber-300'}">${escHtml(status)} · ${escHtml(coverageReason(s.reason))}${s.error ? ' · ' + escHtml(s.error) : ''}</p></div>
      ${s.status !== 'complete' ? `<button data-source-key="${escHtml(s.key)}" ${data.is_crawling ? 'disabled' : ''} class="text-indigo-300 underline disabled:opacity-40">Thử lại nguồn này</button>` : ''}</div>`;
  }).join('');
}

function healthCount(value) {
  const number = Number(value);
  return Number.isFinite(number) ? Math.max(0, Math.floor(number)) : 0;
}

function signalsIsDiscovery(source) {
  return source.source_kind === 'sample' || ['search_free', 'search_grossing', 'activity'].includes(source.ranking_type)
    || ['search_results', 'activity_sample'].includes(source.rank_source);
}

function coverageReason(reason) {
  return ({not_attempted: 'Chưa có snapshot hoặc lần thu được ghi nhận', never_attempted: 'Chưa có lần thu được ghi nhận',
    unverified_completeness: 'Snapshot cũ chưa có xác nhận đầy đủ', source_failed: 'Lần thu gần nhất thất bại',
    snapshot_mismatch: 'Snapshot lưu không khớp số lượng/rank trong xác nhận', provenance_mismatch: 'Xuất xứ snapshot không khớp xác nhận',
    top_n_changed: 'Phạm vi Top N đã đổi', configuration_changed: 'Cấu hình nguồn đã đổi', incomplete_result: 'Kết quả chưa đáp ứng yêu cầu',
    legacy_failure: 'Nhật ký cũ ghi nhận lỗi', legacy_log_without_snapshot: 'Có nhật ký cũ nhưng thiếu snapshot để đối chiếu',
    sample_collected: 'Đã đối chiếu mẫu đã lưu; không xác nhận độ phủ BXH', legacy_sample_observed: 'Có mẫu khám phá cũ được ghi nhận',
    confirmed_complete: 'Snapshot và xác nhận đầy đủ khớp nhau'}[reason] || reason || 'Chưa có chi tiết đối chiếu');
}

async function retryMissingCrawl(event) {
  const button = event.target.closest('button');
  if (!button) return;
  button.disabled = true;
  let refreshed = false;
  try {
    const query = new URLSearchParams();
    if (button.dataset.sourceKey) query.set('source_key', button.dataset.sourceKey);
    const response = await fetch('/api/crawl/retry?' + query, { method: 'POST' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Không thể crawl lại.');
    showToast(data.message);
    await loadMarketSignals();
    refreshed = true;
  } catch (error) { showToast(error.message); }
  finally { if (!refreshed) button.disabled = false; }
}

function renderDataHealth(h) {
  const badge = document.getElementById('dataHealthBadge');
  const map = {
    healthy: ['✅ Ổn định', 'bg-emerald-500/20 text-emerald-300'],
    degraded: ['⚠️ Có nguồn thiếu, cũ hoặc lỗi', 'bg-amber-500/20 text-amber-300'],
    down: ['🚨 Không có nguồn nào đạt yêu cầu', 'bg-rose-500/20 text-rose-300'],
    no_data: ['Chưa có dữ liệu được ghi nhận', 'bg-slate-800 text-slate-300']
  };
  const [label, cls] = map[h.overall_status] || map.no_data;
  if (badge) { badge.textContent = label; badge.className = `px-2 py-0.5 rounded text-[11px] font-bold ${cls}`; }

  const kpis = [
    ['Nguồn OK', h.sources_ok, 'text-emerald-400'],
    ['Nguồn cũ (>36h)', h.sources_stale, 'text-amber-400'],
    ['Nguồn thiếu dữ liệu', h.sources_partial, 'text-amber-400'],
    ['Nguồn đang lỗi', h.sources_failing, 'text-rose-400'],
    ['Nguồn thiếu bằng chứng', h.sources_missing, 'text-slate-300'],
    ['Nguồn chưa kiểm chứng đủ', h.sources_unverified, 'text-amber-400']
  ];
  document.getElementById('dataHealthKpis').innerHTML = kpis.map(([k, v, c]) => `
    <div class="p-3 rounded-lg bg-slate-950 border border-slate-800">
      <p class="text-[10px] text-slate-400 uppercase">${k}</p>
      <p class="text-xl font-black ${c}">${healthCount(v)}</p>
    </div>`).join('') + `<p class="col-span-full text-xs text-slate-300">
      Các chỉ số nguồn chỉ tính cấu hình hiện tại. Trong 30 ngày đến ${escHtml(h.generated_at?.slice(0, 10))}, có ${healthCount(h.days_with_data_30d)} ngày ghi nhận snapshot
      và ${healthCount(h.days_with_complete_charts_30d)} ngày xác nhận đủ ${healthCount(h.expected_charts)} BXH theo cấu hình hiện tại.
      Ô xanh xác nhận đủ bảng; ô vàng có snapshot nhưng chưa đủ bằng chứng. Mẫu Search/activity không chứng minh độ phủ BXH.</p>`;

  const cov = h.daily_coverage || [];
  const maxN = Math.max(1, ...cov.map(c => healthCount(c.records)));
  document.getElementById('dataHealthCoverage').innerHTML = cov.map(c => {
    const records = healthCount(c.records);
    const pct = records ? Math.max(15, Math.round(records / maxN * 100)) : 100;
    const color = !records ? 'bg-slate-700/60' : healthCount(h.expected_charts) > 0 && healthCount(c.complete_charts) === healthCount(h.expected_charts) ? 'bg-emerald-500/70' : 'bg-amber-500/70';
    const title = `${c.date} · ${records} bản ghi · ${healthCount(c.complete_charts)}/${healthCount(h.expected_charts)} BXH xác nhận đủ${c.is_current_day ? ' · Hôm nay đang diễn ra' : ''}`;
    return `<div title="${escHtml(title)}" class="flex-1 rounded-sm ${color}" style="height:${pct}%"></div>`;
  }).join('');

  const statusCls = { ok: 'text-emerald-400', stale: 'text-amber-400', partial: 'text-amber-400', failing: 'text-rose-400', missing: 'text-slate-400', unverified: 'text-amber-400' };
  const statusTxt = { ok: 'OK', stale: 'Cũ', partial: 'Cần đối chiếu', failing: 'Lỗi', missing: 'Thiếu bằng chứng', unverified: 'Chưa kiểm chứng đủ' };
  const chartLabels = {official_chart: 'BXH chính thức', external_chart: 'BXH từ nguồn khai báo'};
  document.getElementById('dataHealthTable').innerHTML = (h.sources || []).map(s => `
    <tr>
      <td class="py-1.5 px-2 text-slate-200">${escHtml(s.platform)}<div class="text-[10px] text-slate-400">${escHtml(chartLabels[s.rank_source] || 'Mẫu khám phá, không phải BXH')}${s.configured === false ? ' · Ngoài cấu hình hiện tại' : ''}</div></td>
      <td class="px-2 text-slate-300">${escHtml(s.country)}</td>
      <td class="px-2 text-slate-300">${escHtml(s.ranking_type)}</td>
      <td class="px-2 ${statusCls[s.status] || ''}"><b>${escHtml(statusTxt[s.status] || s.status)}</b><div class="text-[10px]">${escHtml(coverageReason(s.coverage_reason))}${s.last_error ? ' · ' + escHtml(s.last_error) : ''}</div></td>
      <td class="px-2 text-slate-400">${s.last_success ? `${escHtml(s.last_success)} (${escHtml(s.hours_since_success)}h trước)` : 'Chưa có lần đáp ứng yêu cầu được xác nhận'}</td>
      <td class="px-2 text-right text-slate-300">Lưu ${healthCount(s.observed_items_count)}${!signalsIsDiscovery(s) && s.top_n ? '/' + healthCount(s.top_n) : ''}<div class="text-[10px] text-slate-500">Xác nhận: ${s.recorded_items_count == null ? 'chưa có' : healthCount(s.recorded_items_count)}</div></td>
      <td class="px-2 text-right ${s.failures_7d ? 'text-rose-400 font-bold' : 'text-slate-500'}">${healthCount(s.failures_7d)}</td>
    </tr>`).join('') || '<tr><td colspan="7" class="py-3 text-center text-slate-500">Chưa có dữ liệu nguồn để đối chiếu</td></tr>';
  renderCoverageAudit(h.coverage_audit);
}

function renderCoverageAudit(audit) {
  const summary = document.getElementById('coverageAuditSummary');
  if (!summary) return;
  if (!audit) {
    summary.textContent = 'Chưa tải được đối chiếu độ phủ 30 ngày.';
    for (const id of ['coverageAuditDaily', 'coverageAuditSources', 'coverageAuditLimitations']) document.getElementById(id).innerHTML = '';
    return;
  }
  const counts = audit.ranked_chart_days || {};
  const expected = healthCount(audit.expected_charts);
  const labels = [['complete', 'Đã xác nhận đủ'], ['unverified', 'Có snapshot, chưa kiểm chứng đủ'],
    ['partial', 'Chưa khớp yêu cầu'], ['failed', 'Nguồn báo lỗi'], ['missing', 'Thiếu bằng chứng'], ['configuration_changed', 'Đổi cấu hình nguồn']];
  summary.innerHTML = `<p>${escHtml(audit.start)} → ${escHtml(audit.end)} · ${healthCount(audit.days_with_any_snapshot)} ngày có snapshot, ${healthCount(audit.days_without_any_snapshot)} ngày chưa ghi nhận snapshot.</p>
    <p class="text-slate-400">Đơn vị “BXH × ngày”: ${expected} bảng theo cấu hình hiện tại × ${healthCount(audit.days)} ngày = ${healthCount(audit.expected_ranked_chart_days)} lượt cần đối chiếu. Hôm nay còn đang diễn ra.</p>
    <div class="grid grid-cols-2 md:grid-cols-3 gap-2">${labels.map(([key, label]) => `<div class="rounded-lg border border-slate-800 p-2"><b>${healthCount(counts[key])}</b> ${label}</div>`).join('')}</div>
    <p class="text-amber-200">Ngày có snapshot nhưng chưa kiểm chứng đủ ít nhất một bảng: ${healthCount(audit.days_with_unverified_charts)}. Snapshot cũ vẫn được giữ, không suy ra là chưa crawl.</p>
    <p class="text-slate-400">Ngày chưa có snapshot trong dữ liệu lưu: ${escHtml((audit.missing_snapshot_dates || []).join(', ') || 'không có')}.</p>`;
  document.getElementById('coverageAuditDaily').innerHTML = (audit.daily || []).map(day => `<tr class="border-t border-slate-800">
    <td class="p-2 whitespace-nowrap">${escHtml(day.date)}${day.is_current_day ? ' · đang diễn ra' : ''}</td>
    <td class="p-2 text-right">${healthCount(day.records)}</td><td class="p-2 text-right">${healthCount(day.complete_charts)}/${expected}</td>
    <td class="p-2 text-right">${healthCount(day.unverified_charts)}</td><td class="p-2 text-right">${healthCount(day.partial_charts)}</td>
    <td class="p-2 text-right">${healthCount(day.failed_charts)}</td><td class="p-2 text-right">${healthCount(day.missing_charts)}</td>
    <td class="p-2 text-right">${healthCount(day.changed_config_charts)}</td><td class="p-2 text-right">${healthCount(day.samples_collected)}/${healthCount(audit.expected_samples)}</td></tr>`).join('');
  document.getElementById('coverageAuditSources').innerHTML = (audit.sources || []).map(source => {
    const totals = source.counts || {};
    return `<tr class="border-t border-slate-800"><td class="p-2">${escHtml(source.platform)} / ${escHtml(source.country)} / ${escHtml(source.ranking_type)}<div class="text-slate-500">${signalsIsDiscovery(source) ? 'Mẫu khám phá, không phải BXH' : 'Bảng xếp hạng'} · ${escHtml(source.source_name)}</div></td>
      <td class="p-2 text-right">${healthCount(source.days_with_snapshots)}</td><td class="p-2 text-right">${healthCount(totals.complete)}</td>
      <td class="p-2 text-right">${healthCount(totals.unverified)}</td><td class="p-2 text-right">${healthCount(totals.partial)}</td>
      <td class="p-2 text-right">${healthCount(totals.failed)}</td><td class="p-2 text-right">${healthCount(totals.missing)}</td>
      <td class="p-2 text-right">${healthCount(totals.configuration_changed)}</td><td class="p-2 whitespace-nowrap">${escHtml(source.last_observed_date || 'Chưa có')} / ${escHtml(source.last_complete_date || 'Chưa xác nhận')}</td></tr>`;
  }).join('');
  document.getElementById('coverageAuditLimitations').innerHTML = (audit.limitations || []).map(note => `<li>${escHtml(note)}</li>`).join('');
}

function renderSustainedBreakouts(list, target) {
  const el = document.getElementById('sustainedBreakoutList');
  if (!list || !list.length) {
    el.innerHTML = `<p class="text-xs text-slate-500 py-4 text-center">Chưa có game đủ điều kiện. Cần ít nhất 3 lần quan sát, gồm cả ${target ? 'ngày ' + escHtml(target) : 'hôm nay'}.</p>`;
    return;
  }
  el.innerHTML = list.map(g => {
    const spark = (g.rank_series || []).map(p => `#${p.rank}`).join(' → ');
    return `
    <div class="p-3 rounded-lg bg-slate-950 border border-slate-800 flex items-center gap-3">
      ${g.icon_url ? `<img src="${escHtml(g.icon_url)}" class="w-10 h-10 rounded-lg object-cover" onerror="this.style.display='none'">` : ''}
      <div class="flex-1 min-w-0">
        <p class="text-sm font-bold text-white truncate">${escHtml(g.title)}</p>
        <p class="text-[10px] text-slate-400 truncate">${escHtml(g.platform)} · ${escHtml(g.country)} · ${escHtml(g.ranking_type)} · ${escHtml(g.genre || '')}</p>
        <p class="text-[10px] text-slate-500 truncate" title="${escHtml(spark)}">${escHtml(spark)}</p>
      </div>
      <div class="text-right shrink-0">
        <p class="text-sm font-black text-emerald-400">+${g.net_gain} bậc</p>
        <p class="text-[10px] text-slate-400">${escHtml(g.first_date)} → ${escHtml(g.last_date)}</p>
        <p class="text-[10px] text-slate-400">${g.observations} lần crawl · ổn định ${g.consistency_pct}%</p>
        ${g.is_single_spike ? '<p class="text-[10px] text-amber-400">chủ yếu 1 cú nhảy</p>' : ''}
      </div>
    </div>`;
  }).join('');
}

function renderGenreTrends(data) {
  const meta = document.getElementById('genreTrendsMeta');
  const tw = data.this_week || {}, pw = data.prev_week || {};
  if (meta) {
    meta.textContent = `Tuần này ${tw.start} → ${tw.end} (${tw.snapshot_days || 0} ngày crawl) so với tuần trước ${pw.start} → ${pw.end} (${pw.snapshot_days || 0} ngày crawl). Tỷ trọng có trọng số theo thứ hạng (Top 50).`
      + (data.has_comparison ? '' : ' ⚠️ Chưa đủ dữ liệu 2 tuần để so sánh.');
  }
  const genres = data.genres || [];
  const canvas = document.getElementById('genreTrendsChart');
  if (canvas) {
    if (genreTrendsChartInstance) genreTrendsChartInstance.destroy();
    genreTrendsChartInstance = new Chart(canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels: genres.map(g => g.genre),
        datasets: [
          { label: 'Tuần trước (%)', data: genres.map(g => g.prev_share_pct), backgroundColor: 'rgba(100,116,139,0.5)', borderRadius: 3 },
          { label: 'Tuần này (%)', data: genres.map(g => g.share_pct), backgroundColor: genres.map(g => g.direction === 'up' ? 'rgba(16,185,129,0.8)' : (g.direction === 'down' ? 'rgba(244,63,94,0.8)' : 'rgba(99,102,241,0.8)')), borderRadius: 3 }
        ]
      },
      options: {
        indexAxis: 'y', responsive: true, maintainAspectRatio: false,
        scales: { x: { ticks: { color: '#94a3b8', callback: v => v + '%' }, grid: { color: 'rgba(255,255,255,0.05)' } }, y: { ticks: { color: '#cbd5e1', font: { size: 10 } }, grid: { display: false } } },
        plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 11 } } } }
      }
    });
  }
  const li = g => `<li><span class="font-semibold">${escHtml(g.genre)}</span> <span class="${g.delta_pp >= 0 ? 'text-emerald-400' : 'text-rose-400'}">${g.delta_pp >= 0 ? '+' : ''}${g.delta_pp} điểm %</span>${g.top_titles?.length ? `<br><span class="text-[10px] text-slate-500">${escHtml(g.top_titles.join(', '))}</span>` : ''}</li>`;
  document.getElementById('genreRisingList').innerHTML = (data.rising || []).map(li).join('') || '<li class="text-slate-500">—</li>';
  document.getElementById('genreFallingList').innerHTML = (data.falling || []).map(li).join('') || '<li class="text-slate-500">—</li>';
}

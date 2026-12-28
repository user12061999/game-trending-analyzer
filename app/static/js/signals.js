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
  document.getElementById('crawlCoverageSummary').textContent = `${coverage.date || ''}: ${coverage.complete || 0}/${coverage.expected || 0} nguồn đủ dữ liệu · ${coverage.pending || 0} nguồn cần cập nhật${data.is_crawling ? ' · Đang crawl...' : ''}`;
  document.getElementById('retryMissingCrawlButton').disabled = data.is_crawling || !coverage.pending;
  const labels = { missing: 'Chưa crawl', failed: 'Lỗi', partial: 'Chưa đủ Top N', complete: 'Đã thu thập' };
  document.getElementById('crawlSourceCoverage').innerHTML = (coverage.sources || []).map(s => `<div class="flex flex-wrap gap-2 items-center justify-between border-b border-slate-800 py-1">
    <span>${escHtml(s.platform)} / ${escHtml(s.country)} / ${escHtml(s.ranking_type)} · ${s.items_count}/${s.top_n} · <span class="${s.status === 'complete' ? 'text-emerald-300' : 'text-amber-300'}">${escHtml(labels[s.status] || s.status)}</span>${s.error ? ' · ' + escHtml(s.error) : ''}</span>
    ${s.status !== 'complete' ? `<button data-source-key="${escHtml(s.key)}" ${data.is_crawling ? 'disabled' : ''} class="text-indigo-300 underline disabled:opacity-40">Thử lại nguồn này</button>` : ''}</div>`).join('');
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
    no_data: ['Chưa có lần crawl nào', 'bg-slate-800 text-slate-300']
  };
  const [label, cls] = map[h.overall_status] || map.no_data;
  if (badge) { badge.textContent = label; badge.className = `px-2 py-0.5 rounded text-[11px] font-bold ${cls}`; }

  const kpis = [
    ['Nguồn OK', h.sources_ok, 'text-emerald-400'],
    ['Nguồn cũ (>36h)', h.sources_stale, 'text-amber-400'],
    ['Nguồn thiếu dữ liệu', h.sources_partial, 'text-amber-400'],
    ['Nguồn đang lỗi', h.sources_failing, 'text-rose-400']
  ];
  document.getElementById('dataHealthKpis').innerHTML = kpis.map(([k, v, c]) => `
    <div class="p-3 rounded-lg bg-slate-950 border border-slate-800">
      <p class="text-[10px] text-slate-400 uppercase">${k}</p>
      <p class="text-xl font-black ${c}">${v ?? 0}</p>
    </div>`).join('') + `<p class="col-span-full text-xs text-slate-300">
      Trong 30 ngày đến ${escHtml(h.generated_at?.slice(0, 10))}, có ${h.days_with_data_30d} ngày ghi nhận dữ liệu
      và ${h.days_with_complete_charts_30d} ngày xác nhận thu đủ ${h.expected_charts} BXH theo cấu hình hiện tại.
      Ô xanh đánh dấu ngày đã xác nhận đủ bảng. Ô vàng đánh dấu ngày có dữ liệu nhưng chưa xác nhận đủ bảng.</p>`;

  const cov = h.daily_coverage || [];
  const maxN = Math.max(1, ...cov.map(c => c.records));
  document.getElementById('dataHealthCoverage').innerHTML = cov.map(c => {
    const pct = c.records ? Math.max(15, Math.round(c.records / maxN * 100)) : 100;
    const color = !c.records ? 'bg-slate-700/60' : c.complete_charts === h.expected_charts ? 'bg-emerald-500/70' : 'bg-amber-500/70';
    return `<div title="${c.date} · ${c.records} bản ghi · ${c.complete_charts}/${h.expected_charts} BXH xác nhận đủ" class="flex-1 rounded-sm ${color}" style="height:${pct}%"></div>`;
  }).join('');

  const statusCls = { ok: 'text-emerald-400', stale: 'text-amber-400', partial: 'text-amber-400', failing: 'text-rose-400' };
  const statusTxt = { ok: 'OK', stale: 'Cũ', partial: 'Chưa đủ', failing: 'Lỗi' };
  const chartLabels = {official_chart: 'BXH chính thức', external_chart: 'BXH từ nguồn khai báo'};
  document.getElementById('dataHealthTable').innerHTML = (h.sources || []).map(s => `
    <tr>
      <td class="py-1.5 px-2 text-slate-200">${escHtml(s.platform)}<div class="text-[10px] text-slate-400">${chartLabels[s.rank_source] || 'Khám phá / mẫu tham khảo'}</div></td>
      <td class="px-2 text-slate-300">${escHtml(s.country)}</td>
      <td class="px-2 text-slate-300">${escHtml(s.ranking_type)}</td>
      <td class="px-2 font-bold ${statusCls[s.status] || ''}" title="${escHtml(s.last_error || '')}">${statusTxt[s.status] || s.status}</td>
      <td class="px-2 text-slate-400">${s.last_success ? `${escHtml(s.last_success)} (${s.hours_since_success}h trước)` : 'Chưa từng'}</td>
      <td class="px-2 text-right text-slate-300">${s.last_items_count ?? 0}${chartLabels[s.rank_source] && s.top_n ? '/' + s.top_n : ''}</td>
      <td class="px-2 text-right ${s.failures_7d ? 'text-rose-400 font-bold' : 'text-slate-500'}">${s.failures_7d}</td>
    </tr>`).join('') || '<tr><td colspan="7" class="py-3 text-center text-slate-500">Chưa có nhật ký crawl</td></tr>';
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

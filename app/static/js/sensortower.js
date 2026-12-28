/* Sensor Tower Intelligence UI: Top Publishers, Movers Matrix, ASO Keyword Tracker, Unified App Footprint, Ad Library */

let asoRankChartInstance = null;
let publisherHistoryChartInstance = null;
let selectedAsoKeywordId = null;

// ==========================================
// 1. TOP PUBLISHERS & PORTFOLIO INTELLIGENCE
// ==========================================
async function loadTopPublishers() {
  const tbody = document.getElementById('publishersTableBody');
  if (!tbody) return;
  tbody.innerHTML = '<tr><td colspan="7" class="py-6 text-center text-slate-400">Đang tổng hợp bảng xếp hạng nhà phát hành...</td></tr>';

  const date = document.getElementById('targetDate')?.value || '';
  const platform = document.getElementById('pubFilterPlatform')?.value || 'all';
  const country = document.getElementById('pubFilterCountry')?.value || 'all';
  const rankingType = document.getElementById('pubFilterRankingType')?.value || 'all';
  const sortBy = document.getElementById('pubSortBy')?.value || 'revenue';
  const search = document.getElementById('pubSearchInput')?.value.trim() || '';

  const qs = new URLSearchParams({ platform, country, ranking_type: rankingType, sort_by: sortBy, limit: '50' });
  if (date) qs.set('target_date', date);
  if (search) qs.set('search', search);

  try {
    const res = await fetch(`/api/st/publishers?${qs}`);
    const data = await res.json();
    const list = data.publishers || [];
    const meta = document.getElementById('publishersMetaNote');
    if (meta) {
      meta.textContent = `${data.total_publishers || 0} nhà phát hành trên BXH chính thức (${data.target_date || '--'}) · ${data.note || ''}`;
    }

    if (!list.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="py-6 text-center text-slate-500">Không có dữ liệu nhà phát hành phù hợp bộ lọc.</td></tr>';
      return;
    }

    tbody.innerHTML = list.map((p, idx) => {
      const titlesHtml = (p.top_titles || []).slice(0, 3).map(t => `
        <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300">
          ${t.icon_url ? `<img src="${escHtml(t.icon_url)}" class="w-3.5 h-3.5 rounded object-cover" onerror="this.style.display='none'">` : ''}
          <span class="truncate max-w-[110px]">${escHtml(t.title)}</span>
          <span class="text-indigo-400 font-bold">#${t.rank}</span>
        </span>
      `).join('');

      return `
        <tr onclick="inspectPublisher(${escHtml(JSON.stringify(p.developer))})" class="hover:bg-slate-900/70 transition-colors cursor-pointer">
          <td class="py-3 px-4 font-bold text-indigo-400">#${idx + 1}</td>
          <td class="py-3 px-4">
            <div class="font-bold text-white hover:text-indigo-300">${escHtml(p.developer)}</div>
            <div class="text-[10px] text-slate-400 mt-0.5">${(p.genres || []).map(g => escHtml(g)).join(' · ')}</div>
          </td>
          <td class="py-3 px-4 text-center">
            <span class="px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300 font-bold">${p.unique_games} game</span>
            <p class="text-[10px] text-slate-500 mt-0.5">${p.chart_appearances} vị trí · ${p.top_10_count} Top 10</p>
          </td>
          <td class="py-3 px-4">
            <div class="flex flex-wrap gap-1">${p.countries.map(c => `<span class="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px] font-mono uppercase">${escHtml(c)}</span>`).join('')}</div>
          </td>
          <td class="py-3 px-4 font-semibold text-emerald-400">
            ${escHtml(p.estimated_daily_revenue_formatted || 'N/A')}
            <p class="text-[10px] text-slate-500 font-normal">Ước tính/ngày</p>
          </td>
          <td class="py-3 px-4 text-sky-300 font-medium">
            ${escHtml(p.estimated_daily_downloads_formatted || 'N/A')}
          </td>
          <td class="py-3 px-4"><div class="flex flex-wrap gap-1">${titlesHtml}</div></td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    console.error('Error loading publishers:', err);
    tbody.innerHTML = '<tr><td colspan="7" class="py-6 text-center text-rose-400">Lỗi tải danh sách nhà phát hành.</td></tr>';
  }
}

let portfolioRequest = 0;
async function inspectPublisher(developer) {
  const card = document.getElementById('publisherPortfolioCard');
  if (!card || !developer) return;
  const request = ++portfolioRequest;
  const rivals = document.getElementById('pubRivals');
  rivals.replaceChildren();
  card.classList.remove('hidden');
  card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

  document.getElementById('pubDetailName').textContent = developer;
  document.getElementById('pubDetailTitlesBody').innerHTML = '<tr><td colspan="6" class="py-4 text-center text-slate-400">Đang tải danh mục game...</td></tr>';

  const date = document.getElementById('targetDate')?.value || '';
  const qs = new URLSearchParams({ developer });
  if (date) qs.set('target_date', date);

  try {
    const res = await fetch(`/api/st/publisher?${qs}`);
    const data = await res.json();
    if (request !== portfolioRequest) return;
    if (!res.ok) throw new Error(res.status);
    if (data.error) {
      showToast(data.error);
      card.classList.add('hidden');
      return;
    }

    const s = data.summary || {};
    document.getElementById('pubDetailName').textContent = data.developer || developer;
    document.getElementById('pubDetailMeta').textContent = `Ngày ${data.target_date} · ${s.unique_games || 0} game · ${s.chart_appearances || 0} lần xuất hiện BXH · Rank tốt nhất #${s.best_rank || '--'}`;
    document.getElementById('pubDetailRevDaily').textContent = s.estimated_daily_revenue_formatted || 'N/A';
    document.getElementById('pubDetailRevMonthly').textContent = s.estimated_monthly_revenue_formatted || 'N/A';
    document.getElementById('pubDetailDlDaily').textContent = s.estimated_daily_downloads_formatted || 'N/A';

    const fpBox = document.getElementById('pubDetailFootprint');
    if (!data.rivals.length) rivals.textContent = 'Chưa có studio khác cùng Top 50.';
    for (const rival of data.rivals) {
      const button = document.createElement('button');
      button.className = 'text-left rounded-lg p-3 bg-slate-950 hover:bg-slate-800 text-slate-300';
      const title = document.createElement('strong');
      title.className = 'block text-cyan-300 mb-1';
      title.textContent = rival.developer;
      button.append(title, `${rival.shared} bảng chung · Đối thủ dẫn ${rival.ahead} · Sau ${rival.behind} · Hòa ${rival.shared-rival.ahead-rival.behind}`);
      button.onclick = () => inspectPublisher(rival.developer);
      rivals.append(button);
    }
    fpBox.innerHTML = (data.country_footprint || []).map(f => `
      <div class="px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs">
        <span class="font-bold text-white uppercase">${escHtml(f.country)}</span>
        <span class="text-indigo-400 font-bold ml-1.5">Best #${f.best_rank}</span>
        <span class="text-slate-400 ml-1.5">(${f.unique_games} game · ${f.appearances} bảng)</span>
      </div>
    `).join('');

    const tbody = document.getElementById('pubDetailTitlesBody');
    tbody.innerHTML = (data.titles || []).map(t => `
      <tr onclick="${gameModalAction(t)}" class="hover:bg-slate-900/70 cursor-pointer transition-colors">
        <td class="py-2.5 px-3">
          <div class="flex items-center gap-2.5">
            <img src="${escHtml(t.icon_url || '')}" class="w-8 h-8 rounded-lg object-cover bg-slate-800" onerror="this.style.display='none'">
            <span class="font-semibold text-white hover:text-indigo-400">${escHtml(t.title)}</span>
          </div>
        </td>
        <td class="py-2.5 px-3 text-slate-300">${escHtml(t.platform)}</td>
        <td class="py-2.5 px-3 uppercase font-mono text-slate-300">${escHtml(t.country)}</td>
        <td class="py-2.5 px-3 text-slate-400">${escHtml(t.ranking_type)}</td>
        <td class="py-2.5 px-3 font-bold text-indigo-400">#${t.rank}</td>
        <td class="py-2.5 px-3 text-emerald-400 font-semibold">${escHtml(t.estimated_revenue_daily_formatted || 'N/A')}</td>
      </tr>
    `).join('');

    const canvas = document.getElementById('pubHistoryChart');
    if (canvas && typeof Chart !== 'undefined' && (data.history || []).length) {
      if (publisherHistoryChartInstance) publisherHistoryChartInstance.destroy();
      publisherHistoryChartInstance = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
          labels: data.history.map(h => h.snapshot_date),
          datasets: [
            { label: 'Số game trong Top', data: data.history.map(h => h.unique_games), borderColor: '#818cf8', backgroundColor: 'rgba(129,140,248,0.15)', fill: true, tension: 0.25 },
            { label: 'Lượt xuất hiện BXH', data: data.history.map(h => h.appearances), borderColor: '#34d399', borderDash: [4, 4], tension: 0.25 }
          ]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          scales: { x: { ticks: { color: '#94a3b8', font: { size: 10 } } }, y: { beginAtZero: true, ticks: { color: '#cbd5e1', font: { size: 10 } } } },
          plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 10 } } } }
        }
      });
    }
    lucide.createIcons();
  } catch (err) {
    if (request !== portfolioRequest) return;
    closePublisherDetail();
    showToast('Không tải được danh mục nhà phát hành.');
    console.error('Error loading publisher portfolio:', err);
  }
}

function closePublisherDetail() {
  portfolioRequest++;
  document.getElementById('publisherPortfolioCard')?.classList.add('hidden');
}

function openPublisherFromModal() {
  const dev = currentActiveModalGame?.developer;
  if (!dev) return;
  closeGameModal();
  switchTab('publishers');
  setTimeout(() => inspectPublisher(dev), 120);
}

// ==========================================
// 2. TOP CHARTS MOVERS MATRIX
// ==========================================
async function loadMoversMatrix() {
  const date = document.getElementById('targetDate')?.value || '';
  const platform = document.getElementById('moversPlatform')?.value || 'all';
  const country = document.getElementById('moversCountry')?.value || 'all';
  const rankingType = document.getElementById('moversRankingType')?.value || 'all';

  const qs = new URLSearchParams({ platform, country, ranking_type: rankingType, limit: '20' });
  if (date) qs.set('target_date', date);

  try {
    const res = await fetch(`/api/st/movers?${qs}`);
    const data = await res.json();
    if (date !== document.getElementById('targetDate').value) return;
    const noteEl = document.getElementById('moversMetaNote');
    if (noteEl) {
      noteEl.textContent = `Ngày ${data.target_date || '--'} · Hiển thị ${data.counts?.gainers || 0} game tăng hạng, ${data.counts?.losers || 0} giảm hạng và ${data.counts?.newcomers || 0} mới ghi nhận. ${data.note || ''}`;
    }

    const renderList = (items, kind) => {
      if (!items || !items.length) {
        return '<p class="text-xs text-slate-500 py-6 text-center">Chưa có biến động ở bộ lọc này.</p>';
      }
      return items.map(g => {
        let badge = '';
        if (kind === 'gainer') {
          badge = `<span class="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-400 font-extrabold text-xs">+${g.rank_change_day}</span>`;
        } else if (kind === 'loser') {
          badge = `<span class="px-2 py-0.5 rounded bg-rose-500/20 text-rose-400 font-extrabold text-xs">${g.rank_change_day}</span>`;
        } else {
          badge = `<span class="px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-extrabold text-xs">NEW #${g.rank}</span>`;
        }
        return `
          <div onclick="${gameModalAction(g)}" class="p-2.5 rounded-xl bg-slate-950/80 border border-slate-800 hover:border-indigo-500/60 flex items-center justify-between gap-2.5 cursor-pointer transition-all">
            <div class="flex items-center gap-2.5 min-w-0">
              <img src="${escHtml(g.icon_url || '')}" class="w-9 h-9 rounded-lg object-cover bg-slate-800 shrink-0" onerror="this.style.display='none'">
              <div class="min-w-0">
                <p class="text-xs font-bold text-white truncate">${escHtml(g.title)}</p>
                <p class="text-[10px] text-slate-400 truncate">${escHtml(g.country.toUpperCase())} · ${escHtml(g.ranking_type)} · #${g.rank}</p>
              </div>
            </div>
            <div class="shrink-0 text-right">${badge}</div>
          </div>
        `;
      }).join('');
    };

    document.getElementById('moversGainersList').innerHTML = renderList(data.gainers, 'gainer');
    document.getElementById('moversLosersList').innerHTML = renderList(data.losers, 'loser');
    document.getElementById('moversNewcomersList').innerHTML = renderList(data.newcomers, 'newcomer');
    lucide.createIcons();
  } catch (err) {
    console.error('Error loading movers matrix:', err);
  }
}

// ==========================================
// 3. ASO KEYWORD RANK TRACKER & SHARE OF VOICE
// ==========================================
async function initAsoTrackerTab() {
  await loadAsoKeywordsList();
}

async function loadAsoKeywordsList() {
  const listBox = document.getElementById('asoKeywordsList');
  if (!listBox) return;
  try {
    const res = await fetch('/api/st/aso/keywords');
    const data = await res.json();
    const kws = data.keywords || [];

    if (!kws.length) {
      listBox.innerHTML = '<p class="text-xs text-slate-500 py-4 text-center">Chưa có từ khóa nào. Thêm từ khóa ngách (vd: "tam quốc", "idle rpg", "puzzle") để đo thứ hạng thật.</p>';
      return;
    }

    listBox.innerHTML = kws.map(k => {
      const active = Number(selectedAsoKeywordId) === Number(k.id);
      const cls = active ? 'border-indigo-500 bg-indigo-950/30' : 'border-slate-800 bg-slate-950/70 hover:border-slate-700';
      return `
        <div onclick="selectAsoKeyword(${k.id})" class="p-3 rounded-xl border ${cls} flex items-center justify-between gap-2 cursor-pointer transition-all">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <span class="text-xs font-bold text-white truncate">${escHtml(k.keyword)}</span>
              <span class="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 uppercase">${escHtml(k.country)}</span>
              <span class="text-[10px] text-slate-400">${k.platform === 'mobile_appstore' ? 'iOS' : 'Android'}</span>
            </div>
            <p class="text-[10px] text-slate-500 mt-0.5">
              ${k.last_date ? `Đo gần nhất: ${escHtml(k.last_date)} (${k.last_results_count} KQ)` : 'Chưa chạy đo'}
              ${k.target_game_id ? ` · Mục tiêu: ${escHtml(k.target_game_id)} (${k.target_current_rank ? '#' + k.target_current_rank : 'Chưa lọt Top'})` : ''}
            </p>
          </div>
          <div class="flex items-center gap-1 shrink-0" onclick="event.stopPropagation()">
            <button onclick="refreshAsoKeyword(${k.id})" class="px-2 py-1 rounded-lg bg-emerald-600/20 hover:bg-emerald-600 text-emerald-300 hover:text-white text-[10px] font-bold cursor-pointer" title="Quét thứ hạng ngay">Quét</button>
            <button onclick="deleteAsoKeyword(${k.id})" class="p-1 rounded-lg bg-slate-800 hover:bg-rose-600/40 text-rose-300 cursor-pointer" title="Xóa từ khóa"><i data-lucide="trash-2" class="w-3.5 h-3.5"></i></button>
          </div>
        </div>
      `;
    }).join('');

    if (!selectedAsoKeywordId && kws.length) {
      selectAsoKeyword(kws[0].id);
    }
    lucide.createIcons();
  } catch (err) {
    console.error('Error loading ASO keywords:', err);
  }
}

async function addAsoKeyword(event) {
  event.preventDefault();
  const form = event.target;
  const payload = Object.fromEntries(new FormData(form));
  try {
    const res = await fetch('/api/st/aso/keywords', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.detail || 'Không thêm được từ khóa');
      return;
    }
    form.reset();
    selectedAsoKeywordId = data.id;
    showToast('Đã lưu từ khóa ASO! Đang quét thứ hạng thật...');
    await refreshAsoKeyword(data.id);
  } catch (err) {
    showToast('Lỗi khi thêm từ khóa ASO.');
  }
}

async function refreshAsoKeyword(keywordId) {
  showToast('Đang truy vấn Store Search API...', 'refresh-cw');
  try {
    const res = await fetch(`/api/st/aso/keywords/${keywordId}/refresh`, { method: 'POST' });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.message || data.detail || 'Không quét được từ khóa');
      return;
    }
    selectedAsoKeywordId = keywordId;
    showToast(`Đã ghi nhận ${data.items_count} kết quả thật (${data.snapshot_date})`);
    await loadAsoKeywordsList();
    await selectAsoKeyword(keywordId);
  } catch (err) {
    showToast('Lỗi kết nối khi quét từ khóa.');
  }
}

async function refreshAllAsoKeywords() {
  showToast('Đang quét tất cả từ khóa ASO...', 'refresh-cw');
  try {
    const res = await fetch('/api/st/aso/refresh-all?force=true', { method: 'POST' });
    const data = await res.json();
    if (!res.ok) {
      showToast('Lỗi khi quét hàng loạt từ khóa ASO.');
      return;
    }
    showToast(`Đã quét ${data.refreshed}/${data.total} từ khóa ASO (${data.failed} lỗi).`);
    await loadAsoKeywordsList();
    if (selectedAsoKeywordId) await selectAsoKeyword(selectedAsoKeywordId);
  } catch (err) {
    showToast('Không thể kết nối máy chủ khi quét ASO.');
  }
}

async function deleteAsoKeyword(keywordId) {
  const res = await fetch(`/api/st/aso/keywords/${keywordId}`, { method: 'DELETE' });
  if (res.ok) {
    if (Number(selectedAsoKeywordId) === Number(keywordId)) selectedAsoKeywordId = null;
    await loadAsoKeywordsList();
  }
}

async function selectAsoKeyword(keywordId) {
  selectedAsoKeywordId = keywordId;
  try {
    const res = await fetch(`/api/st/aso/keywords/${keywordId}`);
    const data = await res.json();
    if (data.error) return;

    const kw = data.keyword || {};
    document.getElementById('asoDetailHeading').textContent = `Từ khóa "${kw.keyword}" (${(kw.country || '').toUpperCase()} · ${kw.platform === 'mobile_appstore' ? 'App Store' : 'Google Play'})`;
    document.getElementById('asoDetailMeta').textContent = data.latest_date
      ? `Ngày đo mới nhất: ${data.latest_date}${data.prev_date ? ` · So với: ${data.prev_date}` : ''}`
      : 'Chưa có dữ liệu đo — nhấn "Quét" để lấy vị trí tìm kiếm thật.';

    const sovBox = document.getElementById('asoSovList');
    sovBox.innerHTML = (data.share_of_voice || []).map(s => `
      <div class="flex items-center justify-between text-xs py-1 border-b border-slate-800/60 last:border-0">
        <span class="text-slate-200 truncate max-w-[180px]">${escHtml(s.developer)}</span>
        <span class="text-indigo-300 font-bold">${s.share_pct}% <span class="text-[10px] text-slate-500 font-normal">(${s.titles_in_results} app · #${s.best_rank})</span></span>
      </div>
    `).join('') || '<p class="text-xs text-slate-500">Chưa có dữ liệu Share of Voice.</p>';

    const tbody = document.getElementById('asoResultsBody');
    tbody.innerHTML = (data.results || []).map(r => {
      let deltaHtml = '<span class="text-slate-500">-</span>';
      if (r.rank_change > 0) deltaHtml = `<span class="text-emerald-400 font-bold">+${r.rank_change}</span>`;
      else if (r.rank_change < 0) deltaHtml = `<span class="text-rose-400 font-bold">${r.rank_change}</span>`;
      return `
        <tr class="${r.is_target ? 'bg-indigo-950/30' : 'hover:bg-slate-900/60'}">
          <td class="py-2 px-3 font-bold text-indigo-400">#${r.rank}</td>
          <td class="py-2 px-3">
            <div class="flex items-center gap-2">
              ${r.icon_url ? `<img src="${escHtml(r.icon_url)}" class="w-7 h-7 rounded object-cover bg-slate-800" onerror="this.style.display='none'">` : ''}
              <div>
                <a href="${escHtml(r.store_url)}" target="_blank" rel="noopener noreferrer" class="font-semibold text-white hover:text-indigo-300">${escHtml(r.title)}</a>
                ${r.is_target ? '<span class="ml-1 px-1.5 py-0.5 rounded bg-indigo-600 text-[9px] font-bold text-white">MỤC TIÊU</span>' : ''}
                <p class="text-[10px] text-slate-500 font-mono">${escHtml(r.game_id)}</p>
              </div>
            </div>
          </td>
          <td class="py-2 px-3 text-slate-300">${escHtml(r.developer)}</td>
          <td class="py-2 px-3">${deltaHtml}</td>
        </tr>
      `;
    }).join('') || '<tr><td colspan="4" class="py-6 text-center text-slate-500">Chưa có kết quả tìm kiếm.</td></tr>';

    const canvas = document.getElementById('asoRankHistoryChart');
    if (canvas && typeof Chart !== 'undefined') {
      if (asoRankChartInstance) asoRankChartInstance.destroy();
      const hist = data.history || [];
      asoRankChartInstance = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
          labels: hist.map(h => h.snapshot_date),
          datasets: [{ label: `Thứ hạng ${kw.target_game_id || 'mục tiêu'}`, data: hist.map(h => h.rank), borderColor: '#34d399', tension: 0.25 }]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          scales: { y: { reverse: true, min: 1, ticks: { color: '#cbd5e1', font: { size: 10 } } }, x: { ticks: { color: '#94a3b8', font: { size: 10 } } } },
          plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 10 } } } }
        }
      });
    }
  } catch (err) {
    console.error('Error loading ASO report:', err);
  }
}

// ==========================================
// 4. UNIFIED APP FOOTPRINT & STORE LISTING TRACKER (IN GAME MODAL)
// ==========================================
async function loadUnifiedFootprint(gameId, gameRecord, requestId) {
  const fpBody = document.getElementById('modalUnifiedFootprintBody');
  const sugBox = document.getElementById('modalCrossStoreSuggestions');
  const listBox = document.getElementById('modalListingHistoryList');
  if (!fpBody) return;

  fpBody.innerHTML = '<tr><td colspan="5" class="py-3 text-center text-slate-400">Đang tổng hợp độ phủ đa quốc gia...</td></tr>';
  try {
    const targetDate = document.getElementById('targetDate')?.value || '';
    const qs = targetDate ? `?target_date=${encodeURIComponent(targetDate)}` : '';
    const res = await fetch(`/api/st/app/${encodeURIComponent(gameId)}/unified${qs}`);
    if (!res.ok) return;
    const data = await res.json();
    if (requestId !== undefined && requestId !== modalRequestId) return;

    const linkedProfiles = data.linked_profiles || [];
    const linkedSummary = document.getElementById('modalLinkedPlatformsSummary');
    if (linkedSummary) {
      linkedSummary.innerHTML = linkedProfiles.map(p => `
        <span class="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-200">
          ${escHtml(p.platform)} · <span class="font-mono text-indigo-300">${escHtml(p.game_id)}</span>
        </span>
      `).join('');
    }

    const suggestions = data.suggested_links || [];
    if (sugBox) {
      if (suggestions.length) {
        sugBox.innerHTML = `<span class="text-[11px] text-amber-300">Gợi ý ghép bản khác nền tảng:</span> ` + suggestions.map(s => `
          <button type="button" onclick="linkCrossStoreCandidate(${escHtml(JSON.stringify(gameId))}, ${escHtml(JSON.stringify(gameRecord.platform))}, ${escHtml(JSON.stringify(s.game_id))}, ${escHtml(JSON.stringify(s.platform))}, ${escHtml(JSON.stringify(data.title || ''))})"
            class="px-2 py-0.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/30 text-amber-200 border border-amber-500/30 text-[10px] font-semibold cursor-pointer">
            + Ghép ${escHtml(s.platform)} (${escHtml(s.title)})
          </button>
        `).join(' ');
      } else {
        sugBox.innerHTML = '';
      }
    }

    const fp = data.country_footprint || [];
    fpBody.innerHTML = fp.map(r => `
      <tr class="hover:bg-slate-900/60">
        <td class="py-1.5 px-2.5 text-slate-300">${escHtml(r.platform)}</td>
        <td class="py-1.5 px-2.5 uppercase font-mono text-white font-bold">${escHtml(r.country)}</td>
        <td class="py-1.5 px-2.5 text-slate-400">${escHtml(r.ranking_type)}</td>
        <td class="py-1.5 px-2.5 font-bold text-indigo-400">#${r.rank}</td>
        <td class="py-1.5 px-2.5 text-emerald-400 font-semibold">${escHtml(r.estimated_revenue_daily_formatted || 'N/A')}</td>
      </tr>
    `).join('') || '<tr><td colspan="5" class="py-3 text-center text-slate-500">Chưa có dữ liệu bảng xếp hạng ngày này.</td></tr>';

    const hist = data.listing_history || [];
    if (listBox) {
      listBox.innerHTML = hist.map(h => `
        <div class="p-2.5 rounded-lg bg-slate-950 border border-slate-800 space-y-1 text-[11px]">
          <div class="flex items-center justify-between flex-wrap gap-1.5">
            <span class="font-bold text-white">${escHtml(h.observed_at)} · ${escHtml(h.platform)} (${escHtml(h.country.toUpperCase())})</span>
            <div class="flex items-center gap-1 flex-wrap">
              ${h.version ? `<span class="px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-mono">v${escHtml(h.version)}</span>` : ''}
              ${h.iap_summary ? `<span class="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300">${escHtml(h.iap_summary)}</span>` : ''}
              ${(h.detected_changes || []).map(d => `<span class="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 font-bold">${escHtml(d)}</span>`).join('')}
            </div>
          </div>
          ${h.release_notes ? `<p class="text-slate-400 whitespace-pre-line line-clamp-3">${escHtml(h.release_notes)}</p>` : ''}
        </div>
      `).join('') || '<p class="text-[11px] text-slate-500">Chưa có snapshot thay đổi Store Listing. Bấm "Quét Snapshot Store Ngay" để lưu Icon, Screenshots, Version & Release Notes thật.</p>';
    }
  } catch (err) {
    console.error('Error loading unified footprint:', err);
  }
}

async function linkCrossStoreCandidate(baseId, basePlatform, otherId, otherPlatform, label) {
  const payload = { ios_game_id: '', android_game_id: '', steam_game_id: '', label: label || '' };
  for (const [gid, plat] of [[baseId, basePlatform], [otherId, otherPlatform]]) {
    if (plat === 'mobile_appstore' || gid.startsWith('ios_')) payload.ios_game_id = gid;
    else if (plat === 'mobile_googleplay' || gid.startsWith('gp_')) payload.android_game_id = gid;
    else payload.steam_game_id = gid;
  }
  const res = await fetch('/api/st/app/link', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    showToast('Đã ghép hồ sơ đa nền tảng!');
    loadUnifiedFootprint(currentActiveModalGameId, currentActiveModalGame, modalRequestId);
  } else {
    showToast('Không ghép được 2 ID này.');
  }
}

async function captureLiveListingSnapshot() {
  if (!currentActiveModalGameId || !currentActiveModalGame) return;
  showToast('Đang chụp snapshot trực tiếp từ Store...', 'camera');
  const plat = currentActiveModalGame.platform || 'mobile_appstore';
  const country = currentActiveModalGame.country || 'us';
  try {
    const res = await fetch(`/api/st/app/${encodeURIComponent(currentActiveModalGameId)}/capture-listing?platform=${encodeURIComponent(plat)}&country=${encodeURIComponent(country)}`, { method: 'POST' });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.message || 'Không chụp được snapshot Store.');
      return;
    }
    const ch = (data.changes_detected || []).length ? ` (Phát hiện: ${data.changes_detected.join(', ')})` : '';
    showToast(`Đã lưu Store Listing Snapshot${ch}`);
    loadUnifiedFootprint(currentActiveModalGameId, currentActiveModalGame, modalRequestId);
  } catch (err) {
    showToast('Lỗi khi chụp snapshot Store.');
  }
}

// ==========================================
// 5. SOURCE-BACKED AD INTELLIGENCE LIBRARY
// ==========================================
async function openAdLibraryLinks() {
  const title = document.getElementById('adLibSearchTitle')?.value.trim();
  const box = document.getElementById('adLibraryQuickLinks');
  if (!box) return;
  if (!title) {
    showToast('Nhập tên game để tạo liên kết thư viện quảng cáo.');
    return;
  }
  const res = await fetch(`/api/st/ad-library/links?title=${encodeURIComponent(title)}`);
  const links = await res.json();
  box.innerHTML = [
    ['Meta Ad Library', links.meta_ad_library, 'bg-blue-600/20 text-blue-300 border-blue-500/30'],
    ['TikTok Creative Center', links.tiktok_creative_center, 'bg-pink-600/20 text-pink-300 border-pink-500/30'],
    ['Google Ads Transparency', links.google_ads_transparency, 'bg-emerald-600/20 text-emerald-300 border-emerald-500/30'],
    ['YouTube Ad Search', links.youtube_search, 'bg-rose-600/20 text-rose-300 border-rose-500/30'],
  ].map(([label, url, cls]) => `
    <a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="px-3 py-1.5 rounded-lg border text-xs font-bold ${cls} hover:opacity-90 inline-flex items-center gap-1.5">
      <span>${label}</span>
      <i data-lucide="external-link" class="w-3 h-3"></i>
    </a>
  `).join('');
  lucide.createIcons();
}

async function loadAdCreatives() {
  const box = document.getElementById('savedAdCreativesList');
  if (!box) return;
  try {
    const res = await fetch('/api/st/ad-creatives');
    const data = await res.json();
    const list = data.creatives || [];
    if (!list.length) {
      box.innerHTML = '<p class="text-xs text-slate-500 col-span-full py-3">Chưa có creative thật nào được lưu. Dùng các nút tra cứu Meta/TikTok ở trên rồi dán URL nguồn để lưu thư viện đối thủ của studio.</p>';
      return;
    }
    box.innerHTML = list.map(c => `
      <div class="p-3.5 rounded-xl bg-slate-950 border border-slate-800 space-y-2 text-xs">
        <div class="flex items-start justify-between gap-2">
          <div>
            <span class="font-bold text-white">${escHtml(c.game_title)}</span>
            <span class="ml-1.5 px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-300 text-[10px] font-bold">${escHtml(c.network)} · ${escHtml(c.format)}</span>
          </div>
          <button onclick="deleteAdCreative(${c.id})" class="text-rose-400 hover:text-rose-300 cursor-pointer" title="Xóa"><i data-lucide="trash-2" class="w-3.5 h-3.5"></i></button>
        </div>
        ${c.hook_text ? `<p class="text-amber-300">🎯 Hook: ${escHtml(c.hook_text)}</p>` : ''}
        ${c.notes ? `<p class="text-slate-400">${escHtml(c.notes)}</p>` : ''}
        <div class="flex items-center justify-between text-[10px] text-slate-500 pt-1 border-t border-slate-800/70">
          <span>Quan sát: ${escHtml(c.observed_on)}</span>
          <a href="${escHtml(c.source_url)}" target="_blank" rel="noopener noreferrer" class="text-indigo-400 underline">Mở nguồn Ad Library</a>
        </div>
      </div>
    `).join('');
    lucide.createIcons();
  } catch (err) {
    console.error('Error loading ad creatives:', err);
  }
}

async function saveAdCreative(event) {
  event.preventDefault();
  const form = event.target;
  const payload = Object.fromEntries(new FormData(form));
  const res = await fetch('/api/st/ad-creatives', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.detail || 'Kiểm tra lại URL nguồn và ngày quan sát');
    return;
  }
  form.reset();
  showToast('Đã lưu Ad Creative có nguồn!');
  await loadAdCreatives();
}

async function deleteAdCreative(creativeId) {
  const res = await fetch(`/api/st/ad-creatives/${creativeId}`, { method: 'DELETE' });
  if (res.ok) await loadAdCreatives();
}

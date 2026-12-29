/* Market dashboard: overview, PC/mobile rankings, breakouts, report, crawl trigger, exports */
let overviewRequestId = 0;
let pcRequestId = 0;
let mobileRequestId = 0;
let reportRequestId = 0;
// Toggle Export Menu
function toggleExportMenu() {
  const menu = document.getElementById('exportMenu');
  menu.classList.toggle('hidden');
}
window.addEventListener('click', (e) => {
  if (!e.target.closest('#exportMenu') && !e.target.closest('button[onclick="toggleExportMenu()"]')) {
    document.getElementById('exportMenu')?.classList.add('hidden');
  }
});

let pickRequest = 0;
let opportunityRequest = 0;
const planKey = 'research.prototypePlan.v1';
const capacityInput = document.getElementById('pickCapacity');
const teamInput = document.getElementById('pickTeamHistory');
const costInput = document.getElementById('pickCostLimit');
let prototypePlan = {capacity: 5, estimates: {}, mechanic_estimates: {}, use_team_history: false, cost_limit: null};
try {
  const saved = JSON.parse(localStorage.getItem(planKey));
  if (saved?.estimates && Number.isInteger(saved.capacity) && saved.capacity > 0 && saved.capacity <= 3650) {
    prototypePlan = {...prototypePlan, ...saved};
    capacityInput.value = saved.capacity;
  }
} catch { /* Storage may be disabled. Keep the in-memory plan. */ }

function savePrototypePlan(focusMechanic = '', radarOnly = false) {
  try { localStorage.setItem(planKey, JSON.stringify(prototypePlan)); }
  catch { showToast('Chỉ lưu được kế hoạch trong phiên này.'); }
  loadResearchPicks(0, focusMechanic, radarOnly);
}

function showTeamOptions() {
  teamInput.checked = prototypePlan.use_team_history;
  costInput.value = prototypePlan.cost_limit ?? '';
  document.getElementById('teamBudget').hidden = !teamInput.checked;
  document.getElementById('teamScope').hidden = !teamInput.checked;
}

showTeamOptions();
teamInput.onchange = () => {
  prototypePlan.use_team_history = teamInput.checked;
  showTeamOptions();
  savePrototypePlan('', true);
};
costInput.onchange = () => {
  if (!costInput.reportValidity()) {
    costInput.value = prototypePlan.cost_limit ?? '';
    return;
  }
  prototypePlan.cost_limit = costInput.value === '' ? null : costInput.valueAsNumber;
  savePrototypePlan('', true);
};

function refreshTeamRadar() {
  if (prototypePlan.use_team_history) loadResearchPicks(0, '', true);
}

function bindEffortForm(form, estimates, key) {
  form.onsubmit = event => {
    event.preventDefault();
    const input = form.querySelector('input');
    if (input.value) estimates[key] = input.valueAsNumber;
    else delete estimates[key];
    savePrototypePlan(estimates === prototypePlan.mechanic_estimates ? key : '');
  };
}

capacityInput.onchange = () => {
  if (!capacityInput.reportValidity()) {
    capacityInput.value = prototypePlan.capacity;
    return;
  }
  prototypePlan.capacity = capacityInput.valueAsNumber;
  savePrototypePlan();
};

function renderOpportunities(data, focusMechanic, scope) {
  const list = document.getElementById('opportunityList');
  const previous = new Map(Array.from(list.children, row => [row.dataset.mechanic, row]));
  list.replaceChildren();
  document.getElementById('opportunityStatus').textContent = data.items.length
    ? `${data.date} · Hiển thị ${data.items.length}/${data.eligible} nhóm · ${data.capacity} ngày công mỗi prototype. ${data.curated_only ? 'Chỉ dùng nhãn đã duyệt.' : 'Có thể gồm nhãn suy đoán.'} Dùng được nhãn của ${data.labeled}/${data.total} game Top 50, trong đó ${data.curated} đã duyệt.`
    : data.missing_previous ? `${data.date} · Thiếu bảng ngày ${data.missing_previous} để đo biến động. Hãy chọn ngày có dữ liệu liền trước.`
    : data.curated_only ? 'Chưa có game vừa khớp bộ lọc vừa có nhãn đã duyệt.'
      : `${data.date} · Chưa có game vừa khớp bộ lọc vừa có cơ chế đã nhận diện.`;
  const focusIndex = data.items.findIndex(item => item.mechanic === focusMechanic);
  if (focusMechanic && focusIndex < 0) showToast('Nhóm đã rời Top 5. Chọn cơ chế trong bộ lọc để xem lại.');
  data.items.forEach((item, index) => {
    const lead = item.references[0];
    const parts = item.score_breakdown;
    const row = document.createElement('details');
    row.dataset.mechanic = item.mechanic;
    const old = previous.get(item.mechanic);
    row.className = 'rounded-lg bg-slate-900 p-3 space-y-3';
    row.open = old ? old.open : index === Math.max(0, focusIndex);
    const team = item.team;
    const movement = team && team.base_rank !== team.rank ? ` · Hạng ${team.base_rank} → ${team.rank}` : '';
    const original = team && item.priority_score !== item.score ? ` · Gốc ${item.score}` : '';
    const fit = item.effort_source === 'default' ? 'Chưa ước tính · tạm dùng 12/25 điểm'
      : item.effort_source === 'lead' ? `Theo ${lead.title} · ${item.effort} ngày công`
      : `${item.effort}/${data.capacity} ngày công`;
    const criteria = [['Đà tăng', parts.momentum, 35], ['Mật độ', parts.competition, 15],
      ['Độ tin cậy', parts.evidence, 25], ['Khả thi Unity', parts.prototype_fit, 25]];
    row.innerHTML = `<summary class="cursor-pointer leading-6"><b class="text-teal-300">${index+1}. ${escHtml(item.mechanic)}</b>
        <b class="ml-2 text-white tabular-nums">${item.priority_score ?? item.score}/100${item.effort == null ? ' tạm tính' : ''}</b>${original}${movement}
        <span class="ml-2 text-amber-200">${escHtml(item.decision)}</span> · ${item.candidates} game khớp bộ lọc</summary>
      ${prototypePerformance.teamSummary(item)}
      <dl class="grid grid-cols-2 sm:grid-cols-4 gap-2">${criteria.map(([label, value, max]) =>
        `<div class="rounded-lg bg-slate-950/60 px-3 py-2"><dt class="text-slate-400">${label}</dt><dd class="text-base font-bold text-white tabular-nums">${value}<span class="text-xs text-slate-400">/${max}</span></dd></div>`).join('')}</dl>
      <div class="space-y-1">
        <p>${item.compared ? `${item.rising}/${item.compared} game tăng so với hôm trước` : 'Thiếu mốc hôm trước'} · ${item.week_compared ? `${item.week_rising}/${item.week_compared} tăng so với 7 ngày trước` : 'Thiếu mốc 7 ngày trước'}.</p>
        <p>${item.count} game trong nhóm (${item.share}% mẫu) · ${item.studios} studio có tên · ${item.curated} nhãn đã duyệt. ${item.density_limited ? '<span class="text-amber-200">Mẫu hạn chế, điểm mật độ tối đa 7/15.</span>' : ''}</p>
        <p>Trong 7 ngày, các game khớp bộ lọc có ${item.observed_ranks}/${item.possible_ranks} lượt ghi nhận hạng Top 50.</p>
      </div>
      <p class="text-teal-200">${escHtml(item.next_step)}</p>
      <div class="border-t border-slate-700 pt-2 space-y-1">
        <p class="text-white"><b>Thử nghiệm</b> · ${escHtml(item.experiment)}</p>
        <p><b>Unity</b> · ${escHtml(item.loop)}. ${escHtml(item.scope)}</p>
        <p><b>Chỉ số chơi thử</b> · ${escHtml(item.metric)}</p>
      </div>
      <form class="flex flex-wrap items-center gap-2">
        <label>Ước tính riêng cho ${escHtml(item.mechanic)} (ngày công)
          <input type="number" min="1" max="3650" placeholder="–" value="${item.effort_source === 'mechanic' ? item.effort : ''}" class="w-20 rounded-lg bg-slate-800 p-2 text-white">
        </label>
        <button class="rounded-lg bg-teal-800 px-3 py-2 text-white">Lưu</button>
        <span class="text-slate-400">${escHtml(fit)}</span>
      </form>
      <h4 class="font-semibold text-slate-200">Game tham khảo · Mở hồ sơ để kiểm tra nhãn</h4>`;
    bindEffortForm(row.querySelector('form'), prototypePlan.mechanic_estimates, item.mechanic);
    if (old) row.querySelector('input').value = old.querySelector('input').value;
    for (const game of item.references) {
      const p = document.createElement('p');
      const link = designSource(game);
      if (game.entry) link.textContent = link.textContent.replace('thiếu hạng hôm trước', 'vào Top 50');
      p.append(link, ` · ${game.basis}`);
      row.append(p);
    }
    const ai = document.createElement('button');
    ai.className = 'rounded-lg bg-cyan-900 text-white px-3 py-2';
    ai.textContent = 'Mở phân tích DeepSeek cho game dẫn đầu';
    ai.onclick = async () => {
      await openGameModal(lead.game_id, lead);
      if (currentActiveModalGame?.game_id !== lead.game_id) return;
      const topic = document.getElementById('deepseekTopic');
      topic.value = 'unity_opportunity';
      topic.scrollIntoView({block:'center'});
      topic.focus({preventScroll:true});
    };
    const actions = document.createElement('div');
    actions.className = 'flex flex-wrap gap-2';
    actions.append(prototypeIdeas.saveButton(item, scope), ai);
    row.append(actions);
    list.append(row);
  });
}

function radarFilters() {
  return new URLSearchParams({target_date: document.getElementById('targetDate').value,
    mechanic: document.getElementById('pickMechanic').value,
    curated_only: document.getElementById('curatedOnly').checked,
    country: document.getElementById('pickCountry').value, signal: document.getElementById('pickSignal').value});
}

async function loadResearchPicks(offset = 0, focusMechanic = '', radarOnly = false) {
  // A journal write refreshes only group rankings. Paging the game list and
  // changing the team budget can finish in either order.
  const id = radarOnly ? null : ++pickRequest;
  const radarId = offset ? null : ++opportunityRequest;
  const grid = document.getElementById('researchPicks');
  const status = document.getElementById('pickStatus');
  const prev = document.getElementById('prevPicks');
  const next = document.getElementById('nextPicks');
  if (!radarOnly) {
    prev.disabled = next.disabled = true;
    grid.replaceChildren();
    status.textContent = 'Đang đối chiếu bảng xếp hạng…';
  }
  const params = radarFilters();
  params.set('limit', 3);
  params.set('offset', offset);
  if (!offset) {
    params.set('include_opportunities', 'true');
    if (!radarOnly) document.getElementById('opportunityList').replaceChildren();
    document.getElementById('opportunityStatus').textContent = 'Đang tổng hợp tín hiệu…';
  }
  try {
    const body = JSON.stringify(prototypePlan);
    const res = await fetch(`/api/signals/research-picks?${params}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body
    });
    if (!res.ok) throw new Error(res.status);
    const {games, total, days, opportunities} = await res.json();
    if (opportunities && radarId === opportunityRequest) renderOpportunities(opportunities, focusMechanic, {
      target_date: opportunities.date, country: params.get('country'), signal: params.get('signal'),
      curated_only: opportunities.curated_only, single_mechanic: !!params.get('mechanic'), plan: JSON.parse(body)
    });
    if (id !== pickRequest) return;
    prev.disabled = offset === 0;
    next.disabled = offset + games.length >= total;
    prev.onclick = () => loadResearchPicks(offset - 3);
    next.onclick = () => loadResearchPicks(offset + 3);
    status.textContent = `${days[0]} → ${days[6]} · ` + (total ? `Game ${offset+1}–${offset+games.length} trong ${total} đề xuất` : 'Chưa đủ dữ liệu hoặc không có game khớp bộ lọc.');
    for (const game of games) {
      const card = document.createElement('article');
      card.className = 'glass-card rounded-2xl p-4 space-y-3 min-w-0 text-xs border border-slate-700';
      const platform = {pc_steam:'Steam',mobile_appstore:'iOS',mobile_googleplay:'Android'}[game.platform] || game.platform;
      const chart = {top_free:'Miễn phí',top_grossing:'Doanh thu',most_played:'Chơi nhiều'}[game.ranking_type] || game.ranking_type;
      const reasons = [game.entry ? 'Vào Top 50' : `↑ ${game.gain} bậc`, game.streak >= 2 && `Tăng ${game.streak} ngày liền`,
        game.markets.length > 1 && game.markets.join(' / ').toUpperCase()].filter(Boolean);
      const breakdown = game.score_breakdown || {};
      card.innerHTML = `<div class="flex gap-3 items-center"><div class="min-w-0 flex-1">
        <h3 class="text-white font-bold text-sm truncate" title="${escHtml(game.title)}">${escHtml(game.title)}</h3>
        <p class="text-slate-400 mt-1">${escHtml(`${platform} · ${game.country.toUpperCase()} · ${chart}`)}</p></div>
        <div class="text-right"><b class="text-xl text-white">${game.opportunity_score}</b><small class="block text-slate-500">/100</small></div></div>
        <div class="flex items-center justify-between gap-2"><span class="rounded-full px-2 py-1 bg-indigo-500/15 text-indigo-200 font-semibold">${escHtml(game.score_label || 'Ưu tiên nghiên cứu')}</span><b class="text-slate-300">#${game.rank}</b></div>
        <p class="text-teal-300">${game.origin === 'curated' ? escHtml(game.mechanics.join(' / ')) : ''} <span class="text-slate-400">${escHtml(game.basis)}</span></p>
        <p class="text-emerald-300 font-semibold">${escHtml(reasons.join(' · '))}</p>
        ${game.early ? `<div class="rounded-lg bg-cyan-950/60 p-2 leading-relaxed text-cyan-200">
          <b>Xu hướng sớm</b> · ${game.gain_2d >= 5 ? `+${game.gain_2d} bậc sau 2 ngày` : `Tăng tại ${game.markets.length} thị trường`}
          <p>Cách Top 10 ${game.rank - 10} bậc · Đã kiểm tra đủ Top 10: ${game.top10_days}/7 ngày</p></div>` : ''}
        <details class="text-slate-400"><summary class="cursor-pointer">Điểm prototype${game.effort == null ? ' tạm tính' : ''}</summary><p class="mt-1">Đà tăng ${breakdown.momentum}/30 · Độ bền ${breakdown.consistency}/20 · Thị trường ${breakdown.market_breadth}/15 · Vị trí ${breakdown.position}/10 · Khả thi ${breakdown.prototype_fit}/25${game.effort == null ? ' (mặc định)' : ''}</p></details>
        <form class="flex flex-wrap items-center gap-2 text-slate-300">
          <label>Ước tính (ngày công) <input type="number" min="1" max="3650" placeholder="–" value="${game.effort ?? ''}" class="w-16 rounded-lg bg-slate-900 p-2 text-white"></label>
          <button class="rounded-lg bg-slate-800 px-3 py-2 text-cyan-200">Lưu</button>
        </form>
        <div class="grid grid-cols-7 gap-1 text-center tabular-nums">${game.ranks.map((rank,i) => `<div title="${days[i]}" class="rounded-lg py-1 ${i===6?'bg-indigo-600 text-white':'bg-slate-900 text-slate-300'}"><small>${days[i].slice(-2)}/${days[i].slice(5,7)}</small><br><b>${rank || '–'}</b></div>`).join('')}</div>
        <div class="flex gap-2"><button class="rounded-lg bg-slate-800 px-3 py-2">Hồ sơ</button>
        <button class="flex-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 py-2 font-semibold text-white">Nghiên cứu & chơi thử</button></div>`;
      if (/^https:\/\//i.test(game.icon_url)) {
        const icon = new Image();
        icon.className = 'w-11 h-11 rounded-xl object-cover';
        icon.alt = '';
        icon.onerror = () => icon.remove();
        icon.src = game.icon_url;
        card.firstElementChild.prepend(icon);
      }
      bindEffortForm(card.querySelector('form'), prototypePlan.estimates, `${game.platform}:${game.game_id}`);
      const [profile, prototype] = card.lastElementChild.querySelectorAll('button');
      profile.onclick = () => openGameModal(game.game_id, game);
      prototype.onclick = () => openGameModal(game.game_id, game, true);
      grid.append(card);
    }
  } catch (error) {
    if (id === pickRequest) status.textContent = 'Không tải được danh sách. Hãy thử chọn lại ngày hoặc bộ lọc.';
    if (radarId === opportunityRequest) {
      document.getElementById('opportunityList').replaceChildren();
      document.getElementById('opportunityStatus').textContent = 'Không tải được Radar. Hãy thử chọn lại ngày hoặc bộ lọc.';
    }
  }
}

function renderSnapshotCoverage(data) {
  const el = document.getElementById('snapshotCoverage');
  const c = data.chart_coverage;
  const notes = [(data.chart_entries ? 'BXH ngày ' : 'Chưa có BXH ngày ') + data.target_date];
  if (c.last_observed_at) notes.push('Ghi nhận lúc ' + c.last_observed_at);
  if (data.target_date !== c.today && c.latest_chart_date !== c.today) notes.push('Chưa có BXH hôm nay');
  if (c.latest_chart_date && c.latest_chart_date !== data.target_date) {
    notes.push('BXH gần nhất ngày ' + c.latest_chart_date);
  }
  if (data.chart_entries) {
    notes.push(c.comparable_entries + '/' + data.chart_entries + ' vị trí so sánh được với ngày liền trước');
    if (c.usable_entries < data.chart_entries) notes.push('Đã loại bảng thiếu hạng hoặc báo lỗi khỏi tín hiệu');
  }
  const warning = !c.comparable_entries || c.usable_entries < data.chart_entries || c.latest_chart_date !== c.today;
  el.className = warning ? 'text-xs text-amber-300' : 'text-xs text-slate-400';
  el.textContent = notes.join(' · ');
}

// Load Overview Data
async function loadOverview() {
  loadResearchPicks();
  loadDesignRadar();
  const requestId = ++overviewRequestId;
  const date = document.getElementById('targetDate').value;
  try {
    const country = document.getElementById('overviewCountry')?.value || 'us';
    const res = await fetch(`/api/overview?target_date=${date}&country=${encodeURIComponent(country)}`);
    const data = await res.json();
    if (requestId !== overviewRequestId) return;
    renderSnapshotCoverage(data);
    const canCompare = data.chart_coverage.comparable_entries > 0;

    document.getElementById('statTotalTracked').innerText = (data.total_tracked || 0).toLocaleString();
    document.getElementById('statRecordCount').innerText = `Vị trí BXH: ${data.chart_entries || 0} · Khám phá: ${data.discovery_entries || 0}`;
    const pCounts = data.platform_counts || {};
    document.getElementById('statPlatformSplit').innerText = `PC: ${pCounts.pc_steam || 0} | iOS: ${pCounts.mobile_appstore || 0} | Android: ${pCounts.mobile_googleplay || 0}`;

    if (data.top_steam_ccu && data.top_steam_ccu.length > 0) {
      const topPC = data.top_steam_ccu[0];
      document.getElementById('statPeakGame').innerText = topPC.title;
      document.getElementById('statPeakCCU').innerText = `${(topPC.player_count || 0).toLocaleString()} CCU`;
    } else {
      document.getElementById('statPeakGame').innerText = '—';
      document.getElementById('statPeakCCU').innerText = 'Chưa có dữ liệu Steam';
    }

    if (data.rising_games && data.rising_games.length > 0) {
      const topRiser = data.rising_games[0];
      document.getElementById('statBreakoutGame').innerText = topRiser.title;
      document.getElementById('statBreakoutDelta').innerText = '+' + topRiser.rank_change_day + ' bậc so với ' + topRiser.previous_snapshot_date;
    } else {
      document.getElementById('statBreakoutGame').innerText = '—';
      document.getElementById('statBreakoutDelta').innerText = canCompare ? 'Không có game tăng hạng' : 'Thiếu mốc so sánh theo ngày';
    }

    const risingContainer = document.getElementById('overviewRisingContainer');
    if (data.rising_games && data.rising_games.length > 0) {
      risingContainer.innerHTML = data.rising_games.map(g => {
        const isPC = (g.platform || '').includes('pc');
        return `
          <div onclick="${gameModalAction(g)}" class="glass-card p-4 rounded-xl flex items-center justify-between border border-slate-800 hover:border-indigo-500 cursor-pointer transition-all hover:scale-[1.01]">
            <div class="flex items-center gap-3">
              <img src="${g.icon_url || 'https://placehold.co/80x80/1e293b/white?text=Game'}" class="w-12 h-12 rounded-lg object-cover bg-slate-800" onerror="this.src='https://placehold.co/80x80/1e293b/white?text=Game'">
              <div>
                <h4 class="font-bold text-white text-sm line-clamp-1 hover:text-indigo-400">${g.title}</h4>
                <p class="text-xs text-slate-400 line-clamp-1">${g.developer || g.genre || ''}</p>
                <span class="inline-block mt-1 text-[10px] px-2 py-0.5 rounded-full ${isPC ? 'bg-indigo-500/10 text-indigo-400' : 'bg-pink-500/10 text-pink-400'} font-medium">
                  ${isPC ? 'PC Steam' : 'Mobile'}
                </span>
              </div>
            </div>
            <div class="text-right">
              <span class="text-xs font-semibold px-2.5 py-1 rounded-lg bg-emerald-500/10 text-emerald-400 flex items-center gap-1">
                <i data-lucide="arrow-up" class="w-3.5 h-3.5"></i> +${g.rank_change_day}
              </span>
              <p class="text-[10px] text-slate-500 mt-1">Rank #${g.rank}</p>
            </div>
          </div>
        `;
      }).join('');
    } else {
      risingContainer.textContent = canCompare ? 'Không có game tăng hạng so với ngày liền trước.'
        : 'Chưa có cùng game trên cùng bảng xếp hạng trong hai ngày liên tiếp để so sánh.';
    }

    const topPCList = document.getElementById('topPCList');
    if (data.top_steam_ccu && data.top_steam_ccu.length > 0) {
      topPCList.innerHTML = data.top_steam_ccu.map(g => `
        <div onclick="${gameModalAction(g)}" class="flex items-center justify-between p-2 rounded-lg bg-slate-900/60 hover:bg-slate-900 cursor-pointer transition-colors">
          <div class="flex items-center gap-2.5">
            <span class="text-xs font-bold text-indigo-400 w-5">#${g.rank}</span>
            <img src="${g.icon_url}" class="w-8 h-8 rounded object-cover bg-slate-800" onerror="this.src='https://placehold.co/40x40/1e293b/white?text=PC'">
            <div class="max-w-[150px]">
              <p class="font-medium text-white text-xs truncate hover:text-indigo-400">${g.title}</p>
              <p class="text-[10px] text-emerald-400 truncate font-semibold">${g.estimated_revenue_daily_formatted || 'N/A'}/ngày</p>
            </div>
          </div>
          <span class="text-xs font-bold text-slate-200">${(g.player_count || 0).toLocaleString()} CCU</span>
        </div>
      `).join('');
    } else {
      topPCList.innerHTML = '<p class="text-xs text-slate-500">Chưa có dữ liệu PC.</p>';
    }

    const topMobileList = document.getElementById('topMobileList');
    if (data.top_mobile_grossing && data.top_mobile_grossing.length > 0) {
      topMobileList.innerHTML = data.top_mobile_grossing.map(g => `
        <div onclick="${gameModalAction(g)}" class="flex items-center justify-between p-2 rounded-lg bg-slate-900/60 hover:bg-slate-900 cursor-pointer transition-colors">
          <div class="flex items-center gap-2.5">
            <span class="text-xs font-bold text-emerald-400 w-5">#${g.rank}</span>
            <img src="${g.icon_url}" class="w-8 h-8 rounded-lg object-cover bg-slate-800" onerror="this.src='https://placehold.co/40x40/1e293b/white?text=App'">
            <div class="max-w-[150px]">
              <p class="font-medium text-white text-xs truncate hover:text-emerald-400">${g.title}</p>
              <p class="text-[10px] text-emerald-400 truncate font-semibold">${g.estimated_revenue_daily_formatted || 'N/A'}/ngày</p>
            </div>
          </div>
          <span class="text-xs font-bold text-amber-400">⭐ ${formatRating(g.score)}</span>
        </div>
      `).join('');
    } else {
      topMobileList.innerHTML = '<p class="text-xs text-slate-500">Chưa có dữ liệu Mobile.</p>';
    }

    loadGenreChart();
  } catch (err) {
    console.error("Error loading overview:", err);
  }
  lucide.createIcons();
}

// Load Genre Distribution Chart
async function loadGenreChart() {
  const date = document.getElementById('targetDate').value;
  try {
    const res = await fetch(`/api/genres?target_date=${date}`);
    const data = await res.json();
    if (date !== document.getElementById('targetDate').value) return;
    if (!data.length) {
      document.getElementById('statDominantGenre').innerText = '—';
      document.getElementById('statGenreShare').innerText = 'Chưa có dữ liệu thể loại';
      genreChartInstance?.destroy();
      genreChartInstance = null;
      return;
    }
    if (data && data.length > 0) {
      document.getElementById('statDominantGenre').innerText = data[0].genre || '--';
      document.getElementById('statGenreShare').innerText = `${data[0].count} game · ${data[0].share_pct}% mẫu`;

      const labels = data.map(d => d.genre);
      const counts = data.map(d => d.count);

      const ctx = document.getElementById('genreChart').getContext('2d');
      if (genreChartInstance) genreChartInstance.destroy();

      genreChartInstance = new Chart(ctx, {
        type: 'doughnut',
        data: {
          labels: labels,
          datasets: [{
            data: counts,
            backgroundColor: [
              '#6366f1', '#ec4899', '#10b981', '#f59e0b', '#8b5cf6',
              '#06b6d4', '#3b82f6', '#f43f5e', '#14b8a6', '#64748b'
            ],
            borderWidth: 0
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: {
              position: 'bottom',
              labels: { color: '#94a3b8', font: { size: 10 }, boxWidth: 10 }
            }
          },
          cutout: '65%'
        }
      });
    }
  } catch (err) {
    console.error("Error loading genres:", err);
  }
}

// Load PC Rankings Table
async function loadPCRankings() {
  const requestId = ++pcRequestId;
  const date = document.getElementById('targetDate').value;
  const rankingType = document.getElementById('pcRankingType').value;
  const genre = document.getElementById('pcGenreFilter').value;
  const search = document.getElementById('pcSearchInput').value;

  const tbody = document.getElementById('pcTableBody');
  tbody.innerHTML = '<tr><td colspan="8" class="py-6 text-center text-slate-400">Đang tải danh sách PC...</td></tr>';

  try {
    const mechanics = document.getElementById('pcMechanicsFilter')?.value || 'all';
    const monetization = document.getElementById('pcMonetizationFilter')?.value || 'all';
    const url = `/api/rankings?platform=pc_steam&ranking_type=${rankingType}&genre=${genre}&search=${encodeURIComponent(search)}&target_date=${date}&limit=50&mechanics=${encodeURIComponent(mechanics)}&monetization=${encodeURIComponent(monetization)}`;
    const res = await fetch(url);
    const games = await res.json();
    if (requestId !== pcRequestId) return;

    if (games.length === 0) {
      tbody.innerHTML = '<tr><td colspan="8" class="py-6 text-center text-slate-400">Không tìm thấy tựa game nào phù hợp.</td></tr>';
      return;
    }

    tbody.innerHTML = games.map(g => {
      const deltaBadge = rankMovementBadge(g);

      return `
        <tr class="hover:bg-slate-900/60 transition-colors">
          <td class="py-3 px-4 font-bold text-indigo-400">#${g.rank}</td>
          <td class="py-3 px-4">
            <div class="flex items-center gap-3 cursor-pointer group" onclick="${gameModalAction(g)}">
              <img src="${g.icon_url}" class="w-14 h-8 rounded object-cover bg-slate-800 group-hover:scale-105 transition-transform" onerror="this.src='https://placehold.co/80x40/1e293b/white?text=PC'">
              <div>
                <span class="font-semibold text-white group-hover:text-indigo-400 transition-colors">${g.title}</span>
                <p class="text-[10px] text-slate-400">${g.developer || ''}</p>
              </div>
            </div>
          </td>
          <td class="py-3 px-4 text-slate-300 font-medium">${g.genre || 'Action'}</td>
          <td class="py-3 px-4 text-slate-300">${g.price || 'Free'}</td>
          <td class="py-3 px-4">
            <div class="flex items-center gap-2">
              <span class="font-bold text-white">${(g.player_count || 0).toLocaleString()}</span>
              <span class="text-[10px] text-slate-400">CCU</span>
            </div>
          </td>
          <td class="py-3 px-4">
            <span class="px-2.5 py-1 rounded-lg text-xs font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              ${g.estimated_revenue_daily_formatted || 'N/A'}/ngày
            </span>
          </td>
          <td class="py-3 px-4">${deltaBadge}</td>
          <td class="py-3 px-4 text-center">
            <div class="flex items-center justify-center gap-1.5">
              <button onclick="quickToggleWatchlist('${g.game_id}')" class="p-1.5 rounded-lg bg-slate-800 hover:bg-amber-600/30 text-amber-300 transition-colors" title="Thêm vào Watchlist">
                <i data-lucide="star" class="w-3.5 h-3.5"></i>
              </button>
              <a href="${g.store_url}" target="_blank" class="p-1.5 rounded-lg bg-slate-800 hover:bg-indigo-600 text-slate-300 hover:text-white transition-colors" title="Xem trên Steam">
                <i data-lucide="external-link" class="w-3.5 h-3.5"></i>
              </a>
            </div>
          </td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    console.error("Error loading PC rankings:", err);
  }
  lucide.createIcons();
}

// Load Mobile Rankings Table
async function loadMobileRankings() {
  const requestId = ++mobileRequestId;
  const date = document.getElementById('targetDate').value;
  const country = document.getElementById('mobileCountry').value;
  const store = document.getElementById('mobileStore').value;
  const rankingType = document.getElementById('mobileRankingType').value;
  const search = document.getElementById('mobileSearchInput').value;

  const tbody = document.getElementById('mobileTableBody');
  tbody.innerHTML = '<tr><td colspan="8" class="py-6 text-center text-slate-400">Đang tải danh sách Mobile...</td></tr>';

  try {
    const mechanics = document.getElementById('mobileMechanicsFilter')?.value || 'all';
    const monetization = document.getElementById('mobileMonetizationFilter')?.value || 'all';
    const isSearch = rankingType.startsWith('search_');
    document.getElementById('mobileSourceNote').textContent = isSearch
      ? 'Vị trí tìm kiếm Google Play theo từ khóa, không phải BXH. Không suy ra doanh thu, lượt tải hoặc breakout.'
      : 'BXH cửa hàng và BXH nhập từ nguồn khai báo. Android cần nhập dữ liệu ở Đối Thủ & Nghiên Cứu → Nguồn Android.';
    const url = `/api/rankings?platform=${store}&country=${country}&ranking_type=${rankingType}&search=${encodeURIComponent(search)}&target_date=${date}&limit=50&mechanics=${encodeURIComponent(mechanics)}&monetization=${encodeURIComponent(monetization)}`;
    const res = await fetch(url);
    const games = await res.json();
    if (requestId !== mobileRequestId) return;

    if (games.length === 0) {
      tbody.innerHTML = '<tr><td colspan="8" class="py-6 text-center text-slate-400">Chưa có dữ liệu cho cấu hình này. Bạn có thể nhấn <b>Crawl Dữ Liệu Ngay</b> để kéo dữ liệu về.</td></tr>';
      return;
    }

    tbody.innerHTML = games.map(g => {
      const deltaBadge = rankMovementBadge(g);

      const isIOS = (g.platform || '').includes('appstore');

      return `
        <tr class="hover:bg-slate-900/60 transition-colors">
          <td class="py-3 px-4 font-bold text-emerald-400">#${g.rank}</td>
          <td class="py-3 px-4">
            <div class="flex items-center gap-3 cursor-pointer group" onclick="${gameModalAction(g)}">
              <img src="${g.icon_url}" class="w-10 h-10 rounded-xl object-cover bg-slate-800 group-hover:scale-105 transition-transform" onerror="this.src='https://placehold.co/40x40/1e293b/white?text=App'">
              <div>
                <span class="font-semibold text-white group-hover:text-emerald-400 transition-colors line-clamp-1">${escHtml(g.title)}</span>
                <p class="text-[10px] text-slate-400 line-clamp-1">${escHtml(g.developer || '')}</p>
                <p class="text-[10px] text-amber-300">${escHtml(g.rank_label || '')}</p>
              </div>
            </div>
          </td>
          <td class="py-3 px-4 text-slate-300 font-medium">${escHtml(g.genre || 'N/A')}</td>
          <td class="py-3 px-4">
            <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium ${isIOS ? 'bg-sky-500/10 text-sky-400' : 'bg-emerald-500/10 text-emerald-400'}">
              ${isIOS ? '🍎 iOS' : '🤖 Android'}
            </span>
          </td>
          <td class="py-3 px-4">
            <div class="flex items-center gap-1 text-amber-400 font-medium">
              <i data-lucide="star" class="w-3.5 h-3.5 fill-current"></i> ${formatRating(g.score)}
            </div>
            <p class="text-[10px] text-slate-500">${g.estimated_downloads_formatted || g.estimated_downloads || ''}</p>
          </td>
          <td class="py-3 px-4">
            <span class="px-2.5 py-1 rounded-lg text-xs font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
              ${g.estimated_revenue_daily_formatted || 'N/A'}/ngày
            </span>
          </td>
          <td class="py-3 px-4">${deltaBadge}</td>
          <td class="py-3 px-4 text-center">
            <div class="flex items-center justify-center gap-1.5">
              <button onclick="quickToggleWatchlist('${g.game_id}')" class="p-1.5 rounded-lg bg-slate-800 hover:bg-amber-600/30 text-amber-300 transition-colors" title="Thêm vào Watchlist">
                <i data-lucide="star" class="w-3.5 h-3.5"></i>
              </button>
              <a href="${g.store_url}" target="_blank" class="p-1.5 rounded-lg bg-slate-800 hover:bg-emerald-600 text-slate-300 hover:text-white transition-colors" title="Mở trang Store">
                <i data-lucide="external-link" class="w-3.5 h-3.5"></i>
              </a>
            </div>
          </td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    console.error("Error loading mobile rankings:", err);
  }
  lucide.createIcons();
}

// Load Breakout Radar
async function loadBreakoutRadar() {
  const date = document.getElementById('targetDate').value;
  const grid = document.getElementById('breakoutRadarGrid');
  grid.innerHTML = '<div class="glass-card p-6 rounded-xl col-span-2 text-center text-slate-400">Đang quét radar...</div>';

  try {
    const res = await fetch(`/api/overview?target_date=${date}`);
    const data = await res.json();
    if (date !== document.getElementById('targetDate').value) return;
    const risers = data.rising_games || [];
    const newEntries = data.new_entries || [];

    let html = '';
    if (risers.length > 0) {
      html += risers.map(g => `
        <div onclick="${gameModalAction(g)}" class="glass-card p-4 rounded-xl border border-emerald-500/30 flex items-center justify-between cursor-pointer hover:border-emerald-400 transition-all">
          <div class="flex items-center gap-3">
            <img src="${g.icon_url}" class="w-12 h-12 rounded-xl object-cover bg-slate-800" onerror="this.src='https://placehold.co/48x48/1e293b/white?text=Game'">
            <div>
              <span class="inline-block text-[10px] px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-400 font-bold mb-1">🔥 TĂNG VỌT</span>
              <h4 class="font-bold text-white text-sm line-clamp-1 hover:text-emerald-300">${g.title}</h4>
              <p class="text-xs text-slate-400">${g.genre} • ${g.platform.toUpperCase()}</p>
            </div>
          </div>
          <div class="text-right">
            <span class="text-base font-extrabold text-emerald-400">+${g.rank_change_day}</span>
            <p class="text-[10px] text-slate-400">Hiện tại: #${g.rank}</p>
          </div>
        </div>
      `).join('');
    }

    if (newEntries.length > 0) {
      html += newEntries.map(g => `
        <div onclick="${gameModalAction(g)}" class="glass-card p-4 rounded-xl border border-indigo-500/30 flex items-center justify-between cursor-pointer hover:border-indigo-400 transition-all">
          <div class="flex items-center gap-3">
            <img src="${g.icon_url}" class="w-12 h-12 rounded-xl object-cover bg-slate-800" onerror="this.src='https://placehold.co/48x48/1e293b/white?text=Game'">
            <div>
              <span class="inline-block text-[10px] px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-400 font-bold mb-1">✨ MỚI GHI NHẬN</span>
              <h4 class="font-bold text-white text-sm line-clamp-1 hover:text-indigo-300">${g.title}</h4>
              <p class="text-xs text-slate-400">${g.genre} • ${g.platform.toUpperCase()}</p>
            </div>
          </div>
          <div class="text-right">
            <span class="text-xs font-bold text-indigo-400">Rank #${g.rank}</span>
            <p class="text-[10px] text-slate-400">${escHtml(g.country.toUpperCase())} · ${escHtml(g.ranking_type)}</p>
          </div>
        </div>
      `).join('');
    }

    if (!html) {
      grid.textContent = data.chart_coverage.comparable_entries ? 'Chưa ghi nhận game tăng hạng hoặc game mới trong ngày đã chọn.'
        : 'Chưa đủ dữ liệu của hai ngày liên tiếp để so sánh.';
      return;
    }
    grid.innerHTML = html;
  } catch (err) {
    console.error("Error loading breakout radar:", err);
  }
}


// --- OTHER DASHBOARD HELPERS ---
async function loadMarketReport() {
  const requestId = ++reportRequestId;
  const date = document.getElementById('targetDate').value;
  const container = document.getElementById('reportContent');
  const period = document.getElementById('reportPeriod').value;
  const prototypes = period === 'prototypes';
  const copy = document.getElementById('copyReport');
  const download = document.getElementById('downloadPrototypeWeek');
  currentRawReport = '';
  copy.disabled = download.disabled = true;
  download.hidden = !prototypes;
  document.getElementById('reportExcel').classList.toggle('hidden', prototypes);
  document.getElementById('reportDescription').textContent = prototypes
    ? '7 ngày tính đến ngày đã chọn · Dùng bộ lọc và ngân sách hiện tại của Radar'
    : 'Báo cáo tự động tổng kết biến động thị trường PC & Mobile';
  container.textContent = 'Đang biên soạn báo cáo…';

  try {
    const res = prototypes
      ? await fetch(`/api/report/weekly-prototypes?${radarFilters()}`, {
          method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(prototypePlan)
        })
      : await fetch(`/api/report?target_date=${date}&period=${period}`);
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();
    if (requestId !== reportRequestId) return;
    currentRawReport = data.markdown;
    copy.disabled = !currentRawReport;
    if (prototypes) {
      prototypeWeek.render(container, data);
      download.disabled = false;
      download.onclick = () => prototypeWeek.download(data);
      return;
    }

    let html = escHtml(currentRawReport)
      .replace(/^# (.*$)/gim, '<h1 class="text-xl font-bold text-white mt-4 mb-2">$1</h1>')
      .replace(/^## (.*$)/gim, '<h2 class="text-base font-bold text-indigo-300 mt-5 mb-2">$1</h2>')
      .replace(/^&gt; (.*$)/gim, '<blockquote class="border-l-4 border-indigo-500 pl-3 py-1 bg-slate-900/60 rounded text-slate-300 my-2">$1</blockquote>')
      .replace(/\*\*(.*?)\*\*/gim, '<strong class="text-white font-semibold">$1</strong>')
      .replace(/\*(.*?)\*/gim, '<em class="text-slate-300">$1</em>')
      .replace(/`([^`]+)`/gim, '<code class="bg-slate-800 text-indigo-300 px-1 py-0.5 rounded text-xs">$1</code>')
      .replace(/\n/g, '<br>');

    container.innerHTML = html;
  } catch (err) {
    if (requestId !== reportRequestId) return;
    currentRawReport = '';
    copy.disabled = download.disabled = true;
    container.textContent = 'Không tạo được báo cáo. Kiểm tra ngày đã chọn và thử lại.';
  }
}

async function copyReportMarkdown() {
  if (!currentRawReport) return;
  try {
    await navigator.clipboard.writeText(currentRawReport);
    showToast('Đã sao chép báo cáo Markdown.');
  } catch {
    showToast('Trình duyệt không cho phép sao chép.');
  }
}

async function loadCrawlLogs() {
  const tbody = document.getElementById('logsTableBody');
  tbody.innerHTML = '<tr><td colspan="6" class="py-4 text-center text-slate-400">Đang tải nhật ký...</td></tr>';
  try {
    const res = await fetch('/api/crawl/status');
    const data = await res.json();
    const logs = data.recent_logs || [];
    if (logs.length === 0) {
      tbody.innerHTML = '<tr><td colspan="6" class="py-4 text-center text-slate-400">Chưa có lịch sử crawl.</td></tr>';
      return;
    }

    tbody.innerHTML = logs.map(l => `
      <tr class="hover:bg-slate-900/40">
        <td class="py-2.5 px-4 text-slate-400">${l.crawled_at}</td>
        <td class="py-2.5 px-4 font-medium text-white">${l.platform}</td>
        <td class="py-2.5 px-4 uppercase text-slate-300">${l.country}</td>
        <td class="py-2.5 px-4 text-slate-300">${l.ranking_type}</td>
        <td class="py-2.5 px-4 font-bold text-indigo-400">${l.items_count}</td>
        <td class="py-2.5 px-4">
          <span class="px-2 py-0.5 rounded text-[10px] font-bold ${l.status === 'success' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-rose-500/20 text-rose-400'}">
            ${l.status.toUpperCase()}
          </span>
        </td>
      </tr>
    `).join('');
  } catch (err) {
    console.error("Error loading logs:", err);
  }
}

async function triggerCrawl() {
  const btn = document.getElementById('btnCrawlNow');
  const icon = document.getElementById('crawlIcon');
  btn.disabled = true;
  icon.classList.add('animate-spin');

  showToast('Đang kích hoạt Crawl ngầm cho Steam & Mobile Stores...', 'refresh-cw');

  try {
    const res = await fetch('/api/crawl?countries=us,vn,kr,jp,global', { method: 'POST' });
    const result = await res.json();
    showToast(result.message);

    setTimeout(() => {
      loadOverview();
      loadPCRankings();
      loadMobileRankings();
      loadRadarUpcoming();
      loadWatchlist();
      btn.disabled = false;
      icon.classList.remove('animate-spin');
    }, 5000);
  } catch (err) {
    btn.disabled = false;
    icon.classList.remove('animate-spin');
  }
}


function downloadExcel() {
  const date = document.getElementById('targetDate').value;
  window.location.href = `/api/export/excel?target_date=${date}`;
  showToast('Đang tải file Excel về máy...');
}

function downloadCSV() {
  const date = document.getElementById('targetDate').value;
  window.location.href = `/api/export/csv?target_date=${date}`;
  showToast('Đang tải file CSV về máy...');
}

// Initial Load
function updateMobileRankingOptions() {
  const search = document.getElementById('mobileStore').value === 'mobile_googleplay';
  document.getElementById('mobileRankingType').innerHTML = search
    ? '<option value="top_grossing">BXH Grossing từ nguồn nhập</option><option value="top_free">BXH Free từ nguồn nhập</option><option value="search_free">Tìm kiếm: game miễn phí</option><option value="search_grossing">Tìm kiếm: game kiếm tiền</option>'
    : '<option value="top_grossing">Top Grossing (BXH chính thức)</option><option value="top_free">Top Free (BXH chính thức)</option>';
  document.getElementById('mobileSourceNote').textContent = search
    ? 'Vị trí kết quả tìm kiếm theo từ khóa, không phải BXH Google Play. Không suy ra doanh thu, lượt tải hoặc breakout.'
    : 'Chỉ hiển thị BXH chính thức. Chọn Android để xem riêng dữ liệu khám phá tìm kiếm.';
  loadMobileRankings();
}

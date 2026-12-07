/* Comparable market histories and source-backed event annotations. */
let researchChartInstance = null;
let researchSearchGeneration = 0;
let researchLoadGeneration = 0;

function initResearchTab() {
  if (document.getElementById('researchGame').value) loadResearch();
}

const searchResearchGames = debounce(async () => {
  const generation = ++researchSearchGeneration;
  const q = document.getElementById('researchSearch').value.trim();
  if (!q) return;
  try {
    const response = await fetch(`/api/games/search?q=${encodeURIComponent(q)}&limit=30`);
    if (!response.ok) throw new Error('Không tìm được game');
    const games = await response.json();
    if (generation !== researchSearchGeneration) return;
    const select = document.getElementById('researchGame');
    select.replaceChildren(new Option('Chọn game', ''), ...games.map(g => new Option(`${g.title} · ${g.platform}`, g.game_id)));
    if (!games.length) document.getElementById('researchStatus').textContent = 'Không có game phù hợp.';
  } catch (error) { document.getElementById('researchStatus').textContent = error.message; }
}, 300);

function openResearchGame(id, title) {
  document.getElementById('researchGame').replaceChildren(new Option(title || id, id));
  document.getElementById('researchChart').replaceChildren(new Option('Tự chọn bảng', ''));
  switchTab('research');
}

async function loadResearch(resetChart = false) {
  const gameId = document.getElementById('researchGame').value;
  if (!gameId) return;
  const generation = ++researchLoadGeneration;
  const params = new URLSearchParams({ days: document.getElementById('researchDays').value });
  const end = document.getElementById('targetDate').value;
  if (end) params.set('target_date', end);
  const chartSelect = document.getElementById('researchChart');
  if (!resetChart && chartSelect.value) {
    const [platform, rankingType] = chartSelect.value.split('|');
    params.set('platform', platform);
    params.set('ranking_type', rankingType);
  }
  document.getElementById('researchStatus').textContent = 'Đang tải lịch sử...';
  try {
    const response = await fetch(`/api/research/game/${encodeURIComponent(gameId)}?${params}`);
    if (!response.ok) throw new Error('Không tải được lịch sử');
    const data = await response.json();
    if (generation !== researchLoadGeneration) return;
    if (!chartSelect.value || resetChart) {
      const charts = new Map(data.charts.map(c => [`${c.platform}|${c.ranking_type}`, c]));
      chartSelect.replaceChildren(...Array.from(charts, ([key, c]) => new Option(`${c.platform} · ${c.ranking_type}`, key)));
      if (data.series[0]) chartSelect.value = `${data.series[0].platform}|${data.series[0].ranking_type}`;
    }
    const search = data.series.some(s => s.rank_source !== 'official_chart');
    document.getElementById('researchStatus').textContent = `${data.series.length} thị trường · ${search ? 'Vị trí khám phá, không phải BXH chính thức' : 'Thứ hạng BXH chính thức'} · ngày thiếu dữ liệu được để trống.`;
    renderResearchChart(data);
    renderResearchEvents(data.events);
  } catch (error) { if (generation === researchLoadGeneration) document.getElementById('researchStatus').textContent = error.message; }
}

function renderResearchChart(data) {
  const labels = [...new Set(data.series.flatMap(s => s.points.map(p => p.snapshot_date)))].sort();
  const colors = ['#818cf8', '#34d399', '#fbbf24', '#f472b6', '#22d3ee', '#fb923c'];
  const datasets = data.series.map((series, i) => {
    const points = new Map(series.points.map(p => [p.snapshot_date, p.rank]));
    return { label: series.country.toUpperCase(), data: labels.map(d => points.get(d) ?? null),
      borderColor: colors[i % colors.length], tension: 0, spanGaps: false, pointRadius: 2 };
  });
  if (researchChartInstance) researchChartInstance.destroy();
  researchChartInstance = new Chart(document.getElementById('researchChartCanvas'), {
    type: 'line', data: { labels, datasets },
    plugins: [{ id: 'eventMarkers', afterDatasetsDraw(chart) {
      const { ctx, chartArea, scales } = chart;
      ctx.save(); ctx.strokeStyle = '#94a3b8'; ctx.setLineDash([3, 5]);
      for (const event of data.events) {
        const i = labels.indexOf(event.event_date);
        if (i < 0) continue;
        const x = scales.x.getPixelForValue(i);
        ctx.beginPath(); ctx.moveTo(x, chartArea.top); ctx.lineTo(x, chartArea.bottom); ctx.stroke();
      }
      ctx.restore();
    }}],
    options: { responsive: true, maintainAspectRatio: false, spanGaps: false,
      scales: { y: { reverse: true, title: { display: true, text: 'Vị trí (1 ở trên)' }, ticks: { color: '#cbd5e1' } }, x: { ticks: { color: '#94a3b8' } } },
      plugins: { legend: { labels: { color: '#cbd5e1' } } } }
  });
}

function renderResearchEvents(events) {
  const container = document.getElementById('researchEvents');
  container.replaceChildren();
  if (!events.length) { container.textContent = 'Chưa có mốc sự kiện. Thêm thông tin từ bản cập nhật, thông báo nhà phát hành hoặc trang cửa hàng.'; return; }
  for (const event of events) {
    const row = document.createElement('div');
    row.className = 'p-2 rounded-lg bg-slate-900 flex flex-wrap gap-2 items-center';
    const label = document.createElement('span'); label.textContent = `${event.event_date} · ${event.title} · ${event.notes || ''}`;
    const link = document.createElement('a'); link.textContent = 'Nguồn'; link.className = 'text-indigo-300 underline'; link.href = event.source_url; link.target = '_blank'; link.rel = 'noopener noreferrer';
    const remove = document.createElement('button'); remove.textContent = 'Xóa mốc'; remove.className = 'text-rose-300 ml-auto';
    remove.addEventListener('click', async () => {
      const response = await fetch(`/api/research/events/${event.id}`, { method: 'DELETE' });
      if (response.ok) loadResearch(); else showToast('Không xóa được mốc sự kiện');
    });
    row.append(label, link, remove); container.append(row);
  }
}

async function saveResearchEvent(event) {
  event.preventDefault();
  const gameId = document.getElementById('researchGame').value;
  if (!gameId) { showToast('Chọn game trước khi thêm sự kiện'); return; }
  const response = await fetch(`/api/research/game/${encodeURIComponent(gameId)}/events`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.fromEntries(new FormData(event.target)))
  });
  if (!response.ok) { showToast('Kiểm tra lại ngày, tiêu đề và URL nguồn sự kiện'); return; }
  event.target.reset(); loadResearch();
}

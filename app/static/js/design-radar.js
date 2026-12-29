let designRequest = 0;

function renderGameDNA(dna) {
  const panel = document.getElementById('gameDNA');
  panel.replaceChildren();
  if (!dna) return;
  const paragraph = text => {
    const p = document.createElement('p');
    p.textContent = text;
    panel.append(p);
  };
  paragraph(`${dna.basis} · Kiếm tiền (nhãn đã lưu): ${dna.monetization.join(', ') || 'Chưa có'}`);
  if (!dna.hypotheses.length) paragraph('Chưa đủ dữ liệu. Hãy kiểm tra gameplay trong cửa hàng và lưu nhãn cơ chế.');
  for (const h of dna.hypotheses) {
    paragraph(`${h.name} · Vòng chơi giả định: ${h.loop}. Tiến trình: ${h.progress}. Lý do quay lại: ${h.return_hook}.`);
    paragraph(`Đề xuất thử · ${h.experiment} Đo: ${h.metric.toLowerCase()}.`);
  }
}

function designSource(game) {
  const button = document.createElement('button');
  button.className = 'text-left text-cyan-300 hover:underline break-words';
  const change = game.gain == null ? 'thiếu hạng hôm trước' : `${game.gain > 0 ? '+' : ''}${game.gain} bậc`;
  const chart = {top_free:'Miễn phí',top_grossing:'Doanh thu',most_played:'Chơi nhiều'}[game.ranking_type] || game.ranking_type;
  const platform = {pc_steam:'Steam',mobile_appstore:'iOS',mobile_googleplay:'Android'}[game.platform] || game.platform;
  button.textContent = `${game.title} · ${platform} ${game.country.toUpperCase()} · ${chart} #${game.rank} · ${change}`;
  button.onclick = () => openGameModal(game.game_id, game);
  return button;
}

// Store summaries are restored from SQLite; transient failures can be retried.
const reviewScans = new Map();
const scanKey = game => JSON.stringify([game.platform, game.country, game.game_id]);
let queueController;

async function scanStoreGame(game, signal) {
  const params = new URLSearchParams({platform: game.platform, country: game.country});
  return intelApi(`/gameplay-scan/${encodeURIComponent(game.game_id)}?${params}`, {method:'POST', signal});
}

function reviewQueue(games) {
  for (const game of games) {
    const key = scanKey(game);
    if (game.scan) reviewScans.set(key, game.scan);
    else if (!reviewScans.get(key)?.error) reviewScans.delete(key);
  }
  const queue = document.createElement('details');
  queue.id = 'designQueue';
  queue.className = 'rounded-xl border border-amber-700/40 p-3 space-y-2';
  queue.innerHTML = `<summary class="cursor-pointer font-semibold text-amber-200">Chờ phân loại · ${games.length} game</summary>
    <p class="text-slate-400">Ưu tiên game tăng nhiều bậc nhất trong ngày đã chọn, sau đó theo thứ hạng. Chọn game để kiểm tra và thêm nhãn.</p>
    <input type="search" aria-label="Tìm game chờ phân loại" placeholder="Tìm theo tên game hoặc studio" class="w-full rounded-lg bg-slate-900 p-2">
    <div class="flex flex-wrap items-center gap-2">
      <button id="scanBatch" class="rounded-lg bg-teal-800 px-3 py-2 text-white disabled:opacity-50"></button>
      <button id="retryBatch" class="rounded-lg bg-slate-800 px-3 py-2 text-white">Thử lại lỗi</button>
      <select aria-label="Lọc kết quả quét" class="rounded-lg bg-slate-900 p-2">
        <option value="all">Tất cả</option><option value="found">Có gợi ý</option>
        <option value="strong">Cơ chế có nhiều lần khớp</option>
        <option value="empty">Chưa có gợi ý</option><option value="error">Lỗi</option><option value="new">Chưa quét</option>
      </select>
    </div>
    <p class="text-slate-400">Quét mô tả hiện tại bằng từ khóa Việt, Anh, Nhật, Hàn. Dùng lại kết quả trong 7 ngày. Mức tin cậy dựa trên số lần khớp và ngữ cảnh liệt kê. Mở game để xem dẫn chứng và duyệt nhãn.</p>
    <p role="status" class="text-teal-200"></p>
    <div class="space-y-2"></div><button class="rounded-lg bg-slate-800 px-3 py-2 text-white">Xem thêm</button>`;
  const input = queue.querySelector('input');
  const list = queue.querySelector('div.space-y-2');
  const filter = queue.querySelector('select');
  const status = queue.querySelector('[role=status]');
  const scan = queue.querySelector('#scanBatch');
  const retry = queue.querySelector('#retryBatch');
  const more = queue.lastElementChild;
  let count = 10;
  let running = false;
  let progress = '';
  function state(game) {
    const data = reviewScans.get(scanKey(game));
    return !data ? 'new' : data.error ? 'error' : data.suggestions.length ? 'found' : 'empty';
  }
  function searched() {
    const query = input.value.trim().toLowerCase();
    return games.filter(g => `${g.title} ${g.developer || ''}`.toLowerCase().includes(query));
  }
  function render() {
    const pool = searched();
    const totals = {new: 0, found: 0, error: 0, empty: 0};
    for (const game of pool) totals[state(game)]++;
    const strong = g => reviewScans.get(scanKey(g))?.suggestions?.some(s => s.dimension === 'mechanics' && s.confidence === 'Cao');
    const matches = pool.filter(g => filter.value === 'strong' ? strong(g) : filter.value === 'all' || state(g) === filter.value);
    scan.disabled = !running && !totals.new;
    scan.textContent = running ? 'Dừng quét' : totals.new ? `Quét ${Math.min(10, totals.new)} game chưa quét` : 'Đã quét hết';
    retry.hidden = running || !totals.error;
    status.textContent = `${progress}${totals.found} có gợi ý, ${pool.filter(strong).length} có cơ chế khớp nhiều lần · ${totals.empty} chưa có gợi ý · ${totals.error} lỗi · ${totals.new} chưa quét`;
    list.replaceChildren();
    if (!matches.length) list.textContent = 'Không tìm thấy game phù hợp.';
    for (const game of matches.slice(0, count)) {
      const row = document.createElement('div');
      const button = designSource(game);
      const data = reviewScans.get(scanKey(game));
      button.onclick = () => openGameModal(game.game_id, game, false, data?.scanned_at ? data : true);
      row.append(button, ` · ${game.developer || 'Chưa rõ studio'}`);
      if (data) {
        const note = document.createElement('p');
        note.className = data.error ? 'text-amber-300' : 'text-teal-300';
        note.textContent = data.error || data.suggestions.map(s => `${s.label} (${s.confidence})`).join(' · ') || 'Chưa khớp từ khóa';
        if (data.scanned_at) note.append(` · Quét ${new Date(data.scanned_at).toLocaleDateString('vi-VN')}`);
        row.append(note);
      }
      list.append(row);
    }
    more.hidden = count >= matches.length;
    more.textContent = `Xem thêm · còn ${Math.max(0, matches.length-count)} game`;
  }
  async function runBatch(kind) {
    if (running) { queueController.abort(); return; }
    const batch = searched().filter(g => state(g) === kind).slice(0, 10);
    if (!batch.length) return;
    const controller = queueController = new AbortController();
    running = input.disabled = filter.disabled = true;
    let done = 0;
    progress = `Đang quét 0/${batch.length} · `;
    render();
    async function worker() {
      while (batch.length && !controller.signal.aborted) {
        const game = batch.shift();
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(30000)]);
        try {
          const result = await scanStoreGame(game, signal);
          reviewScans.set(scanKey(game), result);
        } catch (error) {
          if (controller.signal.aborted) return;
          reviewScans.set(scanKey(game), {error: signal.aborted ? 'Quá thời gian tải' : error.message});
        }
        progress = `Đã quét ${++done}/${size} · `;
        render();
      }
    }
    const size = batch.length;
    try { await Promise.all([worker(), worker()]); }
    finally {
      running = input.disabled = filter.disabled = false;
      progress = controller.signal.aborted ? 'Đã dừng · ' : '';
      render();
    }
  }
  scan.onclick = () => runBatch('new');
  retry.onclick = () => runBatch('error');
  filter.onchange = () => { count = 10; render(); };
  input.oninput = () => { count = 10; render(); };
  more.onclick = () => { count += 10; render(); };
  render();
  return queue;
}

async function loadDesignRadar() {
  queueController?.abort();
  const request = ++designRequest;
  const results = document.getElementById('designResults');
  const reviewing = results.querySelector('#designQueue')?.open;
  const status = document.getElementById('designStatus');
  const country = document.getElementById('pickCountry');
  const date = document.getElementById('targetDate').value;
  const params = new URLSearchParams({target_date: date, country: country.value,
    curated_only: document.getElementById('curatedOnly').checked,
    ranking_type: document.getElementById('designChart').value});
  results.replaceChildren();
  status.textContent = 'Đang đối chiếu các cơ chế…';
  try {
    const response = await fetch(`/api/signals/design-radar?${params}`);
    if (!response.ok) throw new Error(response.status);
    const data = await response.json();
    if (request !== designRequest) return;
    const scope = `${country.selectedOptions[0].textContent} · ${date}`;
    const origins = data.origins;
    status.textContent = `${scope} · ${data.total} game · ${origins.curated} đã duyệt · ${origins.title} suy đoán từ tên · ${origins.genre} từ thể loại · ${origins.unknown} chưa nhận diện.`
      + (data.curated_only ? ' Chỉ tính nhãn đã duyệt. Tắt bộ lọc để xem các gợi ý từ tên và thể loại.' : '');
    if (!data.total) {
      status.textContent = `${scope} · Không có dữ liệu Top 50 phù hợp.`;
      return;
    }
    results.innerHTML = `<p class="text-slate-400 leading-relaxed">Tỷ trọng trong mẫu Top 50, mỗi game tính một lần trên mỗi nền tảng và có thể mang nhiều nhãn. Chọn biến động tốt nhất so với hôm trước trên cùng bảng và thị trường. Nhóm ít game có thể do thiếu nhãn. Mở từng dòng để kiểm tra nguồn.</p>
      <div class="space-y-1" id="designSegments"></div>
      <h3 class="font-bold text-sm text-white">Ý tưởng thử từ các nhóm đang tăng</h3>
      <p class="text-slate-400">Mỗi nhóm lấy một game tăng mạnh nhất để gợi ý bài thử theo mẫu. Bấm tên game để xem Game DNA.</p>
      <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-3" id="designIdeas"></div>`;
    const segments = document.getElementById('designSegments');
    if (data.unclassified?.length) {
      const queue = reviewQueue(data.unclassified);
      queue.open = Boolean(reviewing);
      segments.before(queue);
    }
    for (const s of data.segments) {
      const row = document.createElement('details');
      row.className = 'rounded-lg bg-slate-900 p-2';
      row.innerHTML = `<summary class="cursor-pointer"><b class="text-teal-300">${escHtml(s.name)}</b> · ${s.count} game (${s.share}%) · ${s.curated} đã duyệt · ${s.studios} studio có tên · ${s.compared ? `${s.rising}/${s.compared} game so sánh được tăng hạng` : 'Thiếu dữ liệu so sánh'}</summary>`;
      row.firstElementChild.append(s.week_compared ? ` · ${s.week_rising}/${s.week_compared} tăng so với 7 ngày trước` : ' · Thiếu mốc 7 ngày');
      const filter = document.createElement('button');
      filter.className = 'mt-2 rounded-lg bg-teal-900 px-3 py-2 text-teal-100';
      filter.textContent = `Lọc đề xuất theo ${s.name} trên mọi bảng`;
      filter.onclick = () => {
        document.getElementById('pickMechanic').value = s.name;
        loadResearchPicks();
        document.getElementById('researchHeading').scrollIntoView({block: 'center'});
      };
      row.append(filter);
      for (const game of s.members) {
        const p = document.createElement('p');
        p.className = 'mt-2';
        p.append(designSource(game), ` · ${game.developer || 'Chưa rõ studio'} · ${game.basis}`);
        if (game.week_gain != null) p.append(` · 7 ngày: ${game.week_gain > 0 ? '+' : ''}${game.week_gain} bậc`);
        row.append(p);
      }
      segments.append(row);
    }
    const ideas = document.getElementById('designIdeas');
    if (!data.ideas.length) ideas.textContent = data.curated_only
      ? 'Chưa có game tăng hạng với cơ chế đã duyệt. Mở Game DNA để kiểm tra và lưu nhãn.'
      : 'Chưa có game tăng hạng với cơ chế đã nhận diện.';
    for (const idea of data.ideas) {
      const card = document.createElement('article');
      card.className = 'rounded-xl bg-slate-900 p-3 space-y-2 leading-relaxed';
      card.innerHTML = `<b class="text-teal-300">${escHtml(idea.name)}</b><p>${escHtml(idea.experiment)}</p>
        <p>Giới hạn hôm nay: ${escHtml(idea.constraint)}</p>
        <p class="text-white">Đo: ${escHtml(idea.metric)}</p><p class="text-slate-400">${escHtml(idea.source.basis)}</p>`;
      card.append(designSource(idea.source));
      ideas.append(card);
    }
  } catch {
    if (request === designRequest) status.textContent = 'Không tải được phân tích. Hãy chọn lại bảng xếp hạng.';
  }
}

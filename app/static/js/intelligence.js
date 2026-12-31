/* Active watch targets, chart imports, review histories and personal research. */
let intelReady = false;
let intelPanel = 'monitor';
let intelImportDigest = null;
let intelBriefMarkdown = '';
let intelRefreshTimer = null;
let intelCatalog = null;
let intelSearchSequence = 0;
let androidSourceRevision = 0;

async function intelApi(path, options = {}) {
  const response = await fetch('/api/intelligence' + path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Kiểm tra lại dữ liệu nhập.');
  return body;
}

function intelMessage(text) { document.getElementById('intelMessage').textContent = text; }
function intelJson(method, data) { return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }; }
function intelSafeLink(url, label = 'Nguồn') {
  return /^https?:\/\//i.test(url || '') ? `<a href="${escHtml(url)}" target="_blank" rel="noopener noreferrer" class="text-indigo-300 underline">${escHtml(label)}</a>` : '<span class="text-slate-500">Chưa ghi URL nguồn</span>';
}

async function initIntelligence() {
  try {
    if (!intelReady) {
      intelCatalog = await intelApi('/segments');
      for (const [dimension, elementId] of [['mechanics', 'intelMechanics'], ['monetization', 'intelMonetization']]) {
        document.getElementById(elementId).innerHTML = intelCatalog[dimension].map(tag => `<label><input name="${dimension}" type="checkbox" value="${escHtml(tag)}"> ${escHtml(tag)}</label>`).join('');
        const pref = document.getElementById(dimension === 'mechanics' ? 'intelPrefMechanics' : 'intelPrefMonetization');
        pref.replaceChildren(...intelCatalog[dimension].map(tag => new Option(tag, tag)));
      }
      document.getElementById('intelNavigation').addEventListener('click', event => {
        const button = event.target.closest('[data-panel]'); if (button) showIntelPanel(button.dataset.panel);
      });
      document.getElementById('intelTargetForm').addEventListener('submit', addIntelTarget);
      document.getElementById('intelTargetPlatform').addEventListener('change', () => {
        const steam = document.getElementById('intelTargetPlatform').value === 'pc_steam';
        document.getElementById('intelTargetCountry').value = steam ? 'global' : 'vn';
        document.getElementById('intelTargetRanking').value = steam ? 'most_played' : 'top_grossing';
      });
      document.getElementById('intelRefresh').addEventListener('click', refreshIntelWatchlist);
      document.getElementById('intelReload').addEventListener('click', loadIntelMonitor);
      document.getElementById('intelUnread').addEventListener('change', loadIntelChanges);
      document.getElementById('intelTargets').addEventListener('submit', saveIntelTarget);
      document.getElementById('intelTargets').addEventListener('click', event => {
        const button = event.target.closest('[data-target-reviews]');
        if (!button) return;
        const form = button.closest('form');
        selectIntelGame(form.dataset.gameId, form.dataset.title, form.dataset.platform);
        document.getElementById('intelReviewPlatform').value = form.dataset.platform;
        document.getElementById('intelReviewCountry').value = form.dataset.country;
        showIntelPanel('reviews'); loadIntelReviews();
      });
      document.getElementById('intelChanges').addEventListener('click', async event => {
        const button = event.target.closest('[data-acknowledge]');
        if (!button) return;
        try { await intelApi(`/changes/${button.dataset.acknowledge}/acknowledge`, { method: 'POST' }); await loadIntelChanges(); } catch (error) { intelMessage(error.message); }
      });
      document.getElementById('intelImportForm').addEventListener('submit', event => { event.preventDefault(); previewIntelImport(); });
      document.getElementById('intelImportForm').addEventListener('change', invalidateIntelPreview);
      document.getElementById('intelImportForm').addEventListener('input', invalidateIntelPreview);
      for (const eventName of ['input', 'change']) document.getElementById('androidSourceForm').addEventListener(eventName, () => {
        androidSourceRevision++;
        document.getElementById('androidSourceCheck').textContent = 'Cấu hình đã đổi. Bấm “Kiểm tra kết nối” để kiểm tra các bảng hôm nay trước khi lưu.';
      });
      document.getElementById('intelCommitImport').addEventListener('click', commitIntelImport);
      document.getElementById('intelGameSearch').addEventListener('input', debounce(searchIntelGames, 300));
      document.getElementById('intelGame').addEventListener('change', () => {
        const gid = document.getElementById('intelGame').value;
        const steam = /^\d+$/.test(gid);
        document.getElementById('intelReviewPlatform').value = steam ? 'pc_steam' : (gid.startsWith('gp_') ? 'mobile_googleplay' : 'mobile_appstore');
        if (steam) document.getElementById('intelReviewCountry').value = 'global';
        else if (document.getElementById('intelReviewCountry').value === 'global') document.getElementById('intelReviewCountry').value = 'vn';
        if (intelPanel === 'segments') loadIntelSegments().catch(error => intelMessage(error.message));
      });
      document.getElementById('intelLoadReviews').addEventListener('click', loadIntelReviews);
      document.getElementById('intelSegmentForm').addEventListener('submit', saveIntelSegments);
      document.getElementById('intelPreferences').addEventListener('submit', saveIntelPreferences);
      document.getElementById('intelDownloadBrief').addEventListener('click', () => {
        if (!intelBriefMarkdown) return;
        const url = URL.createObjectURL(new Blob([intelBriefMarkdown], { type: 'text/markdown;charset=utf-8' }));
        const link = document.createElement('a'); link.href = url; link.download = 'personal_research_brief.md'; link.click(); URL.revokeObjectURL(url);
      });
      intelReady = true;
      await searchIntelGames();
    }
    await showIntelPanel(intelPanel);
  } catch (error) { intelMessage(error.message); }
}

async function showIntelPanel(panel) {
  if (!intelReady) { intelPanel = panel; await initIntelligence(); return; }
  intelPanel = panel;
  document.querySelectorAll('[data-intel-panel]').forEach(el => el.classList.toggle('hidden', el.dataset.intelPanel !== panel));
  document.querySelectorAll('#intelNavigation button').forEach(button => { button.className = `px-3 py-2 rounded-lg ${button.dataset.panel === panel ? 'bg-indigo-600' : 'bg-slate-800'}`; });
  document.getElementById('intelGamePicker').classList.toggle('hidden', !['reviews', 'segments'].includes(panel));
  intelMessage('');
  try {
    if (panel === 'monitor') await loadIntelMonitor();
    if (panel === 'android') await loadIntelImports();
    if (panel === 'segments') await loadIntelSegments();
    if (panel === 'brief') { await loadIntelPreferences(); await loadIntelBrief(); }
  } catch (error) { intelMessage(error.message); }
}

async function initSegmentFilters() {
  try {
    const catalog = await intelApi('/segments');
    for (const prefix of ['pc', 'mobile']) {
      document.getElementById(prefix + 'MechanicsFilter').replaceChildren(new Option('Tất cả / chưa lọc', 'all'), ...catalog.mechanics.map(t => new Option(t, t)));
      document.getElementById(prefix + 'MonetizationFilter').replaceChildren(new Option('Tất cả / chưa lọc', 'all'), ...catalog.monetization.map(t => new Option(t, t)));
    }
  } catch (error) { console.error('Không tải được nhãn phân khúc:', error); }
}

function selectIntelGame(gameId, title, platform) {
  const select = document.getElementById('intelGame');
  select.replaceChildren(new Option(`${title} · ${platform}`, gameId));
}

async function searchIntelGames() {
  const sequence = ++intelSearchSequence;
  const q = document.getElementById('intelGameSearch').value;
  try {
    const games = await intelApi('/games?q=' + encodeURIComponent(q));
    if (sequence !== intelSearchSequence) return;
    document.getElementById('intelGame').replaceChildren(new Option('Chọn game', ''), ...games.map(g => new Option(`${g.title} · ${g.platform}`, g.game_id)));
  } catch (error) { intelMessage(error.message); }
}

async function addIntelTarget(event) {
  event.preventDefault();
  try {
    const target = await intelApi('/targets', intelJson('POST', Object.fromEntries(new FormData(event.target))));
    intelMessage(`Đã theo dõi ${target.title} (${target.country}). Bấm “Cập nhật store & review” để lập mốc đầu tiên.`);
    await loadIntelMonitor();
  } catch (error) { intelMessage(error.message); }
}

const INTEL_CHART_STATUS = { in_top: 'Có trong BXH', outside_top: 'Ngoài Top đã quan sát', unavailable: 'Chưa có BXH phù hợp', stale: 'BXH đã cũ', partial: 'Bảng chưa đủ, không xác định ngoài Top', source_error: 'Nguồn BXH lỗi' };

async function loadIntelMonitor() {
  const data = await intelApi('/targets');
  const run = data.monitor.latest_run;
  document.getElementById('intelMonitorStatus').textContent = data.monitor.running ? 'Đang thu thập store và review...' :
    `Tự cập nhật hằng ngày sau tác vụ crawl. Lần gần nhất: ${run ? `${run.started_at} · ${run.status}` : 'chưa chạy'}.`;
  document.getElementById('intelRefresh').disabled = data.monitor.running;
  document.getElementById('intelTargets').innerHTML = data.targets.map(t => {
    const obs = t.latest_observation;
    const metadata = obs ? `${obs.metadata_status === 'success' ? 'Store OK' : 'Store lỗi'} · ${obs.observed_at}` : 'Chưa có lần quan sát';
    return `<form data-target-id="${t.id}" data-game-id="${escHtml(t.game_id)}" data-title="${escHtml(t.title)}" data-platform="${escHtml(t.platform)}" data-country="${escHtml(t.country)}" class="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
      <p class="font-bold text-white">${escHtml(t.title)} <span class="font-normal text-slate-400">${escHtml(t.platform)} / ${escHtml(t.country)} / ${escHtml(t.ranking_type)}</span></p>
      <p class="text-slate-400">${escHtml(metadata)} · ${escHtml(INTEL_CHART_STATUS[obs?.chart_status] || 'Chưa có BXH')}${obs?.rank != null ? ' #' + obs.rank : ''}${obs?.top_n ? ' (Top ' + obs.top_n + ')' : ''}</p>
      <p class="text-slate-300">Phiên bản: ${escHtml(obs?.version || 'N/A')} · Giá: ${obs?.price_amount != null ? escHtml(obs.price_amount + ' ' + (obs.currency || '')) : 'N/A'} · Rating: ${obs?.rating != null ? formatRating(obs.rating) : 'N/A'} · ${intelSafeLink(obs?.source_url)}</p>
      ${obs?.error ? `<p class="text-amber-300">${escHtml(obs.error)}</p>` : ''}
      <div class="flex flex-wrap gap-3 items-center">${[['active', 'Bật theo dõi'], ['track_updates', 'Phiên bản'], ['track_price', 'Giá'], ['track_rating', 'Rating'], ['track_rank', 'Rank'], ['notify', 'Gửi cảnh báo']].map(([key, label]) => `<label><input name="${key}" type="checkbox" ${t[key] ? 'checked' : ''}> ${label}</label>`).join('')}
      <label>Ngưỡng rank <input name="rank_threshold" type="number" min="1" max="100" value="${t.rank_threshold}" class="w-14 bg-slate-900 rounded p-1"></label>
      <button class="bg-indigo-600 rounded px-2 py-1">Lưu</button><button type="button" data-target-reviews="1" class="text-indigo-300 underline">Xem review</button></div></form>`;
  }).join('') || '<p class="text-slate-400">Chưa có mục tiêu. Nhập ID game ở trên hoặc thêm game từ bảng xếp hạng vào Watchlist.</p>';
  await loadIntelChanges();
  clearTimeout(intelRefreshTimer);
  if (data.monitor.running && currentTabId === 'intelligence') intelRefreshTimer = setTimeout(() => loadIntelMonitor().catch(e => intelMessage(e.message)), 5000);
}

async function saveIntelTarget(event) {
  event.preventDefault();
  const form = event.target;
  const payload = { rank_threshold: Number(form.elements.rank_threshold.value) };
  for (const name of ['active', 'track_updates', 'track_price', 'track_rating', 'track_rank', 'notify']) payload[name] = form.elements[name].checked;
  try { await intelApi(`/targets/${form.dataset.targetId}`, intelJson('PUT', payload)); intelMessage('Đã lưu cấu hình theo dõi.'); await loadIntelMonitor(); }
  catch (error) { intelMessage(error.message); }
}

async function refreshIntelWatchlist() {
  try { const result = await intelApi('/refresh', { method: 'POST' }); intelMessage(result.message || 'Đã có tác vụ đang chạy.'); await loadIntelMonitor(); }
  catch (error) { intelMessage(error.message); }
}

async function loadIntelChanges() {
  const changes = await intelApi('/changes?days=7&unread_only=' + document.getElementById('intelUnread').checked);
  document.getElementById('intelChanges').innerHTML = changes.map(c => `<div class="p-3 rounded-lg border ${c.acknowledged ? 'border-slate-800' : 'border-amber-500/30'}">
    <b>${escHtml(c.title)} · ${escHtml(c.country)}</b><p>${escHtml(c.summary)}</p><p class="text-slate-400">${escHtml(c.observed_at)} · ${intelSafeLink(c.source_url)}</p>
    ${c.acknowledged ? '<span class="text-slate-500">Đã đọc</span>' : `<button data-acknowledge="${c.id}" class="text-indigo-300 underline mt-1">Đánh dấu đã đọc</button>`}</div>`).join('') || '<p class="text-slate-400">Chưa có thay đổi đáp ứng điều kiện trong 7 ngày. Lần đầu cập nhật chỉ lập mốc nền.</p>';
}

function invalidateIntelPreview() { intelImportDigest = null; document.getElementById('intelCommitImport').disabled = true; }
function intelImportPayload(preview) {
  const form = document.getElementById('intelImportForm');
  const body = new FormData(form);
  body.set('complete', String(form.elements.complete.checked)); body.set('verified', String(form.elements.verified.checked));
  body.set('preview', String(preview));
  if (intelImportDigest) body.set('expected_digest', intelImportDigest);
  return body;
}
async function previewIntelImport() {
  invalidateIntelPreview();
  try {
    const result = await intelApi('/android/import', { method: 'POST', body: intelImportPayload(true) });
    document.getElementById('intelImportPreview').textContent = result.valid
      ? `${result.rows_count} dòng · ${result.charts_count} bảng hợp lệ.\n${result.provenance_note}\n\n` + result.preview_rows.map(r => `${r.snapshot_date} | ${r.country} | ${r.ranking_type} | #${r.rank} | ${r.title} | ${r.game_id}`).join('\n')
      : result.errors.join('\n');
    if (result.valid) { intelImportDigest = result.digest; document.getElementById('intelCommitImport').disabled = false; }
  } catch (error) { document.getElementById('intelImportPreview').textContent = error.message; }
}
async function commitIntelImport() {
  if (!intelImportDigest) return;
  document.getElementById('intelCommitImport').disabled = true;
  try {
    const result = await intelApi('/android/import', { method: 'POST', body: intelImportPayload(false) });
    if (!result.valid) throw new Error(result.errors.join('; '));
    intelMessage(result.status === 'already_imported' ? 'File này đã được nhập; không tạo bản ghi trùng.' : `Đã nhập ${result.rows_count} dòng BXH từ nguồn khai báo.`);
    invalidateIntelPreview(); await loadIntelImports();
  } catch (error) { intelMessage(error.message); invalidateIntelPreview(); }
}
async function loadIntelImports() {
  await loadAndroidSource();
  const imports = await intelApi('/android/imports');
  document.getElementById('intelImports').innerHTML = imports.map(i => `<div class="p-2 bg-slate-950 rounded">${escHtml(i.imported_at)} · ${escHtml(i.source_name)} · ${i.rows_count} dòng · ${intelSafeLink(i.source_url)}</div>`).join('') || '<p class="text-slate-400">Chưa nhập BXH Android.</p>';
}

async function loadAndroidSource() {
  const data = await intelApi('/android/source');
  const form = document.getElementById('androidSourceForm');
  for (const name of ['source_name', 'feed_url', 'source_url', 'top_n']) form.elements[name].value = data[name] ?? '';
  for (const name of ['enabled', 'verified']) form.elements[name].checked = data[name] === true;
  for (const kind of ['top_free', 'top_grossing']) form.elements[kind].checked = data.ranking_types.includes(kind);
  [...form.elements.countries.options].forEach(option => { option.selected = data.countries.includes(option.value); });
  form.elements.token.value = '';
  form.elements.clear_token.checked = false;
  androidSourceRevision++;
  document.getElementById('androidSourceStatus').textContent = data.feed_url
    ? `${data.enabled ? 'Đang bật' : 'Đang tắt'} · ${data.has_token ? 'Đã lưu token' : 'Không dùng token'} · Trạng thái cấu hình chưa xác nhận feed hôm nay hợp lệ. Sau khi bật, nguồn được cập nhật theo lịch crawl và cơ chế chạy bù.`
    : 'Chưa cấu hình nguồn Android thực tế nên chưa thể xác nhận kết nối hoặc chất lượng BXH. Bổ sung URL nguồn có quyền sử dụng và token nếu cần.';
  document.getElementById('androidSourceCheck').textContent = 'Chưa chạy kiểm tra kết nối cho cấu hình đang hiển thị.';
}

function androidSourcePayload(form) {
  const payload = { source_name: form.elements.source_name.value.trim(), feed_url: form.elements.feed_url.value.trim(),
    source_url: form.elements.source_url.value.trim(), top_n: Number(form.elements.top_n.value),
    countries: [...form.elements.countries.selectedOptions].map(option => option.value),
    ranking_types: ['top_free', 'top_grossing'].filter(kind => form.elements[kind].checked),
    enabled: form.elements.enabled.checked, verified: form.elements.verified.checked };
  if (form.elements.clear_token.checked) payload.token = '';
  else if (form.elements.token.value.trim()) payload.token = form.elements.token.value.trim();
  return payload;
}

async function testAndroidSource() {
  const form = document.getElementById('androidSourceForm');
  if (!form.reportValidity()) return;
  const revision = androidSourceRevision;
  const button = document.getElementById('androidSourceTest');
  const output = document.getElementById('androidSourceCheck');
  button.disabled = true;
  output.textContent = 'Đang kiểm tra các thị trường và loại bảng đã chọn cho hôm nay. Không lưu cấu hình hoặc dữ liệu.';
  try {
    const data = await intelApi('/android/source/test', intelJson('POST', androidSourcePayload(form)));
    if (revision !== androidSourceRevision) { output.textContent = 'Cấu hình đã đổi trong khi kiểm tra. Kiểm tra lại để có kết quả khớp cấu hình hiện tại.'; return; }
    output.textContent = `${data.valid ? 'Tất cả bảng được yêu cầu hợp lệ' : 'Có bảng chưa hợp lệ'} · ${data.checked_at}\n`
      + data.checks.map(row => `${row.valid ? 'OK' : 'LỖI'} | ${row.snapshot_date} | ${row.country} | ${row.ranking_type} | Top ${row.top_n} | ${row.valid ? row.rows_count + ' dòng' : row.error}`).join('\n')
      + '\n\n' + data.provenance_note;
  } catch (error) { if (revision === androidSourceRevision) output.textContent = error.message; }
  finally { button.disabled = false; }
}

async function saveAndroidSource(event) {
  event.preventDefault();
  const payload = androidSourcePayload(event.target);
  try {
    await intelApi('/android/source', intelJson('PUT', payload));
    await loadAndroidSource();
    intelMessage('Đã lưu cấu hình nguồn Android. Kiểm tra kết nối chỉ đọc feed; chọn crawl các bảng còn thiếu khi muốn lưu dữ liệu.');
  } catch (error) { document.getElementById('androidSourceStatus').textContent = error.message; }
}

async function retryAndroidSource() {
  try {
    const status = await fetch('/api/crawl/status').then(response => response.json());
    if (status.is_crawling) { intelMessage('Một tác vụ crawl đang chạy.'); return; }
    const sources = (status.coverage?.sources || []).filter(source => source.source_name === 'android_feed' && source.status !== 'complete');
    if (!sources.length) { intelMessage('Chưa bật nguồn Android hoặc các bảng hôm nay đã đủ dữ liệu.'); return; }
    const response = await fetch('/api/crawl/retry?android_only=true', { method: 'POST' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Không thể crawl nguồn Android.');
    intelMessage(data.message + ' Xem kết quả tại Tín Hiệu Thị Trường → Sức Khỏe Dữ Liệu.');
  } catch (error) { intelMessage(error.message); }
}

async function loadIntelReviews() {
  const gid = document.getElementById('intelGame').value;
  if (!gid) { intelMessage('Chọn game để phân tích.'); return; }
  const params = new URLSearchParams({ platform: document.getElementById('intelReviewPlatform').value, country: document.getElementById('intelReviewCountry').value, days: document.getElementById('intelReviewDays').value });
  const eventDate = document.getElementById('intelReviewEvent').value; if (eventDate) params.set('event_date', eventDate);
  try {
    const data = await intelApi(`/reviews/${encodeURIComponent(gid)}?${params}`);
    const latestFetch = data.recent_fetches[0];
    const summary = period => `${period.start} → ${period.end}: ${period.reviews} review / ${period.sample_days} ngày có mẫu · ${period.negative_reviews} tiêu cực (${period.negative_pct ?? 'N/A'}%)`;
    document.getElementById('intelReviewResults').innerHTML = `<p class="text-amber-300">${escHtml(data.note)}</p><p>${escHtml(summary(data.before))}</p><p>${escHtml(summary(data.after))}</p>
      <p class="font-bold">${data.has_comparison ? 'Tỷ lệ tiêu cực thay đổi ' + data.negative_delta_pp + ' điểm %' : 'Chưa đủ mẫu để kết luận thay đổi'}</p>
      ${data.categories.map(c => `<div class="p-3 bg-slate-950 rounded-lg space-y-1"><b>${escHtml(c.label)}</b><p>Trước: ${c.before.mentions}/${data.before.negative_reviews} review tiêu cực · Sau: ${c.after.mentions}/${data.after.negative_reviews}${c.delta_pp == null ? ' · Chưa đủ mẫu nhóm' : ' · ' + c.delta_pp + ' điểm %'}</p>
        ${[...c.before.quotes, ...c.after.quotes].map(q => `<blockquote class="text-slate-400">${escHtml(q.published_at.slice(0, 10))} — ${escHtml(q.text)} · ${intelSafeLink(q.source_url)}</blockquote>`).join('')}</div>`).join('')}
      <p class="text-slate-400">${latestFetch ? 'Lần tải gần nhất: ' + escHtml(latestFetch.fetched_at + ' · ' + latestFetch.status) : 'Chưa tải review cho thị trường này; thêm mục tiêu và cập nhật Watchlist.'}</p>
      ${latestFetch?.error ? `<p class="text-amber-300">Không tải được mẫu review mới: ${escHtml(latestFetch.error)}. Các mẫu đã lưu vẫn được giữ lại.</p>` : ''}`;
  } catch (error) { intelMessage(error.message); }
}

async function loadIntelSegments() {
  const gid = document.getElementById('intelGame').value;
  if (!gid) return;
  const data = await intelApi('/segments/' + encodeURIComponent(gid));
  const form = document.getElementById('intelSegmentForm');
  form.querySelectorAll('input[type=checkbox]').forEach(input => { input.checked = data[input.name].includes(input.value); });
  form.elements.source_url.value = data.source_url || ''; form.elements.notes.value = data.notes || '';
  document.getElementById('intelSegmentStatus').textContent = data.updated_at ? `Nhãn do người dùng biên tập · cập nhật ${data.updated_at}` : 'Chưa gắn nhãn. Không chọn nhãn nghĩa là chưa phân loại.';
}
async function saveIntelSegments(event) {
  event.preventDefault();
  const gid = document.getElementById('intelGame').value;
  if (!gid) { intelMessage('Chọn game trước khi lưu phân khúc.'); return; }
  const form = new FormData(event.target);
  try { await intelApi('/segments/' + encodeURIComponent(gid), intelJson('PUT', { mechanics: form.getAll('mechanics'), monetization: form.getAll('monetization'), source_url: form.get('source_url'), notes: form.get('notes') })); intelMessage('Đã lưu phân khúc cho game.'); await loadIntelSegments(); }
  catch (error) { intelMessage(error.message); }
}

async function loadIntelPreferences() {
  const data = await intelApi('/preferences'); const form = document.getElementById('intelPreferences');
  for (const key of ['countries', 'platforms', 'mechanics', 'monetization']) [...form.elements[key].options].forEach(o => { o.selected = data[key].includes(o.value); });
  form.elements.watchlist_only.checked = data.watchlist_only; form.elements.days.value = data.days; form.elements.rank_threshold.value = data.rank_threshold;
}
async function saveIntelPreferences(event) {
  event.preventDefault(); const form = event.target;
  const payload = { watchlist_only: form.elements.watchlist_only.checked, days: Number(form.elements.days.value), rank_threshold: Number(form.elements.rank_threshold.value) };
  for (const key of ['countries', 'platforms', 'mechanics', 'monetization']) payload[key] = [...form.elements[key].selectedOptions].map(o => o.value);
  try { await intelApi('/preferences', intelJson('PUT', payload)); await loadIntelBrief(true); intelMessage('Đã lưu bộ lọc và bản tin. Bản tin tự cập nhật sau tác vụ theo dõi mỗi ngày.'); }
  catch (error) { intelMessage(error.message); }
}
async function loadIntelBrief(save = false) {
  const data = await intelApi('/brief', save ? { method: 'POST' } : {});
  intelBriefMarkdown = data.markdown;
  document.getElementById('intelBriefCards').innerHTML = data.items.map(item => `<div class="p-3 bg-slate-950 border border-slate-800 rounded-lg space-y-1"><b>${escHtml(item.title)} · ${escHtml(item.country)}</b><p>${escHtml(item.summary)}</p><p class="text-amber-200">Cần kiểm tra: ${escHtml(item.action)}</p>${intelSafeLink(item.source_url)}</div>`).join('');
  document.getElementById('intelBrief').textContent = data.markdown;
}

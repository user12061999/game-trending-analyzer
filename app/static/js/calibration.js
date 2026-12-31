/* Revenue model calibration tab */

function fmtUsd(v) {
  if (v == null) return '--';
  if (v >= 1e6) return '$' + (v / 1e6).toFixed(2) + 'M';
  if (v >= 1e3) return '$' + (v / 1e3).toFixed(1) + 'K';
  return '$' + Math.round(v);
}

function errBadge(pct) {
  if (pct == null) return '';
  const abs = Math.abs(pct);
  const cls = abs <= 25 ? 'text-emerald-400' : (abs <= 60 ? 'text-amber-400' : 'text-rose-400');
  return `<span class="${cls}">(${pct > 0 ? '+' : ''}${pct}%)</span>`;
}

function toggleCalibPcFields() {
  const platform = document.getElementById('calibPlatform')?.value;
  const isPc = platform === 'pc_steam';
  document.getElementById('calibPcFields')?.classList.toggle('hidden', !isPc);
  const form = document.getElementById('calibForm');
  if (form) {
    const charts = isPc ? ['most_played'] : (platform === 'mobile_googleplay'
      ? ['external_top_grossing', 'external_top_free', 'top_grossing', 'top_free'] : ['top_grossing', 'top_free']);
    form.elements.ranking_type.innerHTML = charts.map(value => `<option value="${value}">${value}</option>`).join('');
    form.elements.country.value = isPc ? 'global' : 'us';
  }
}

async function loadCalibration() {
  try {
    const data = await fetch('/api/calibration').then(r => r.json());
    renderCalibration(data);
  } catch (e) {
    console.error('Error loading calibration:', e);
  }
}

function renderCalibration(data) {
  renderCalibrationReadiness(data.readiness);
  const headers = document.getElementById('calibTable').closest('table').querySelectorAll('thead th');
  headers[2].textContent = 'Rank TB kỳ';
  headers[3].textContent = 'Thật / kỳ';
  headers[4].textContent = 'Mô hình / kỳ';
  if (data.bounds) document.getElementById('calibBounds').textContent = `${data.bounds[0]}–${data.bounds[1]}`;
  const chips = (data.factors || []).map(f =>
    `<span class="px-2 py-1 rounded-lg bg-slate-900 border border-slate-700"><b>${escHtml(f.platform)}:${escHtml(f.country)}:${escHtml(f.ranking_type)}</b> ×${f.factor} <span class="text-slate-500">(${f.points} game)</span></span>`);
  for (const [p, v] of Object.entries(data.platform_factors || {})) {
    chips.push(`<span class="px-2 py-1 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-200"><b>${escHtml(p)}: các QG khác</b> ×${v}</span>`);
  }
  document.getElementById('calibFactors').innerHTML = chips.join('') ||
    '<span class="text-slate-500">Chưa có điểm dữ liệu — mô hình đang dùng hệ số mặc định ×1.0.</span>';

  const validation = data.validation || {};
  document.getElementById('calibValidation').textContent = (validation.mape_pct == null
    ? 'Chưa có tập kiểm định riêng. Sai số trên điểm hiệu chỉnh chưa chứng minh độ chính xác dự báo.'
    : `MAPE trên ${validation.points} điểm kiểm định riêng: ${validation.mape_pct}%.`) + ' Nguồn do người dùng cung cấp, chưa được hệ thống xác minh nội dung.';
  document.getElementById('calibTable').innerHTML = (data.points || []).map(p => `
    <tr>
      <td class="py-1.5 px-2 text-slate-200">${escHtml(p.game_title)}<div class="text-[10px] text-slate-500">${escHtml(p.source || '')}<br>${escHtml(p.period_start || 'Kỳ cũ')} → ${escHtml(p.period_end || 'chưa ghi')} · ${p.is_validation ? 'Kiểm định' : 'Hiệu chỉnh'}${p.eligible_for_readiness === false ? ' · Chưa đủ điều kiện dữ liệu' : ''}</div></td>
      <td class="px-2 text-slate-300">${escHtml(p.platform)} / ${escHtml(p.country)} · ${escHtml(p.ranking_type || '')}</td>
      <td class="px-2 text-right text-slate-300">#${p.rank}</td>
      <td class="px-2 text-right font-bold text-white">${fmtUsd(p.actual_monthly_revenue)}</td>
      <td class="px-2 text-right text-slate-300">${fmtUsd(p.model_monthly_raw)} ${errBadge(p.raw_error_pct)}</td>
      <td class="px-2 text-right text-slate-300">${fmtUsd(p.model_monthly_calibrated)} ${errBadge(p.calibrated_error_pct)}</td>
      <td class="px-2 text-right"><button onclick="deleteCalibrationPoint(${p.id})" class="text-rose-400 hover:text-rose-300" title="Xóa">✕</button></td>
    </tr>`).join('') || '<tr><td colspan="7" class="py-3 text-center text-slate-500">Chưa có dữ liệu</td></tr>';
}

async function submitCalibrationPoint(ev) {
  ev.preventDefault();
  const form = ev.target;
  const payload = Object.fromEntries(new FormData(form).entries());
  const res = await fetch('/api/calibration', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
  });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.message || 'Dữ liệu không hợp lệ', 'alert-triangle');
    return;
  }
  form.reset();
  toggleCalibPcFields();
  renderCalibration(data.report);
  showToast('Đã lưu và cập nhật hệ số hiệu chỉnh');
}

async function deleteCalibrationPoint(id) {
  if (!confirm('Xóa điểm dữ liệu này?')) return;
  const data = await fetch(`/api/calibration/${id}`, { method: 'DELETE' }).then(r => r.json());
  renderCalibration(data.report);
}

let calibrationImportPreview = null;

function renderCalibrationReadiness(readiness) {
  const box = document.getElementById('calibDatasetReadiness');
  if (!box) return;
  const labels = {needs_training_data: 'Cần thêm dữ liệu thật', needs_validation_data: 'Cần game kiểm định riêng', ready_for_review: 'Đủ mẫu để xem xét sai số'};
  const scopes = readiness?.scopes || [];
  box.innerHTML = scopes.map(scope => `<div class="rounded-lg border border-slate-700 bg-slate-950 p-3">
      <b>${escHtml(scope.platform)} / ${escHtml(scope.country)} / ${escHtml(scope.ranking_type)}</b>
      <p>${scope.training_games}/${scope.target_training_games} game hiệu chỉnh · ${scope.validation_games} game kiểm định · ${escHtml(labels[scope.status] || scope.status)}${scope.missing_training_games ? ` (còn thiếu ít nhất ${scope.missing_training_games} game hiệu chỉnh)` : ''}.</p>
    </div>`).join('') || '<p class="text-amber-200">Chưa có bộ số liệu thật đủ phạm vi để đánh giá độ chính xác mô hình.</p>';
  if (readiness?.ineligible_points) box.innerHTML += `<p class="text-amber-300">${readiness.ineligible_points} điểm cũ thiếu phạm vi hoặc xung đột chưa được tính vào mức sẵn sàng.</p>`;
}

function calibrationImportScope() {
  return {platform: document.getElementById('calibImportPlatform').value,
    country: document.getElementById('calibImportCountry').value,
    ranking_type: document.getElementById('calibImportChart').value};
}

function clearCalibrationImportPreview() {
  calibrationImportPreview = null;
  const confirmation = document.getElementById('calibImportConfirmed');
  if (confirmation) confirmation.checked = false;
  const results = document.getElementById('calibImportResults');
  if (results) results.textContent = '';
  updateCalibrationImportButton();
}

function updateCalibrationImportButton() {
  const button = document.getElementById('calibImportCommit');
  if (button) button.disabled = !(calibrationImportPreview?.preview_token && document.getElementById('calibImportConfirmed')?.checked);
}

function syncCalibrationImportScope() {
  const platform = document.getElementById('calibImportPlatform').value;
  const country = document.getElementById('calibImportCountry');
  const chart = document.getElementById('calibImportChart');
  const charts = platform === 'pc_steam' ? ['most_played'] : (platform === 'mobile_googleplay'
    ? ['external_top_grossing', 'external_top_free', 'top_grossing', 'top_free'] : ['top_grossing', 'top_free']);
  chart.innerHTML = charts.map(value => `<option value="${value}">${value}</option>`).join('');
  country.value = platform === 'pc_steam' ? 'global' : (country.value === 'global' ? 'us' : country.value);
  country.disabled = platform === 'pc_steam';
  clearCalibrationImportPreview();
}

async function readCalibrationCsvFile(event) {
  clearCalibrationImportPreview();
  const file = event.target.files?.[0];
  if (!file) return;
  document.getElementById('calibImportCsv').value = '';
  if (file.size > 250000) { showToast('CSV không được vượt quá 250 KB.', 'alert-triangle'); return; }
  try {
    const content = await file.text();
    if (event.target.files?.[0] === file) document.getElementById('calibImportCsv').value = content;
  }
  catch (error) { showToast('Không đọc được CSV UTF-8.', 'alert-triangle'); }
}

async function previewCalibrationImport(event) {
  event.preventDefault();
  clearCalibrationImportPreview();
  const csvText = document.getElementById('calibImportCsv').value;
  const scope = calibrationImportScope();
  const results = document.getElementById('calibImportResults');
  results.textContent = 'Đang kiểm tra dữ liệu, chưa lưu...';
  try {
    const response = await fetch('/api/calibration/import/preview', {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify({csv_text: csvText, scope})});
    const preview = await response.json();
    if (!response.ok) throw new Error(preview.message || 'CSV không hợp lệ; kiểm tra các cột theo mẫu.');
    // A response for an edited CSV must never re-enable confirmation.
    if (csvText !== document.getElementById('calibImportCsv').value || JSON.stringify(scope) !== JSON.stringify(calibrationImportScope())) return;
    const errors = preview.errors || [];
    const proposed = preview.proposed_readiness;
    results.innerHTML = `<p class="text-amber-200">${preview.valid ? `${preview.row_count} dòng hợp lệ. Xem trước chưa lưu dữ liệu.` : 'CSV có lỗi; chưa có dòng nào được lưu.'}</p>
      ${errors.map(error => `<p class="text-rose-300">${error.row_number ? `Dòng ${error.row_number}: ` : ''}${escHtml(error.message)}</p>`).join('')}
      ${proposed ? `<p>Sau nhập: ${proposed.training_games} game hiệu chỉnh, ${proposed.validation_games} game kiểm định trong phạm vi đã chọn.</p>` : ''}
      <div class="overflow-x-auto"><table class="w-full text-left"><thead><tr><th>Dòng</th><th>Game</th><th>Kỳ đo</th><th>Doanh thu USD</th><th>Tập</th></tr></thead><tbody>
      ${(preview.rows || []).slice(0, 30).filter(row => row.point).map(row => `<tr class="border-t border-slate-800"><td class="p-1">${row.row_number}</td><td class="p-1">${escHtml(row.point.game_title)}</td><td class="p-1">${escHtml(row.point.period_start)} → ${escHtml(row.point.period_end)}</td><td class="p-1">${fmtUsd(row.point.actual_monthly_revenue)}</td><td class="p-1">${row.point.is_validation ? 'Kiểm định' : 'Hiệu chỉnh'}</td></tr>`).join('')}
      </tbody></table></div>${preview.row_count > 30 ? '<p>Hiển thị 30 dòng đầu; toàn bộ dòng đều đã được kiểm tra.</p>' : ''}`;
    if (preview.valid) calibrationImportPreview = {...preview, csv_text: csvText, scope};
    updateCalibrationImportButton();
  } catch (error) { results.textContent = error.message; }
}

async function commitCalibrationImport() {
  if (!calibrationImportPreview || !document.getElementById('calibImportConfirmed').checked) return;
  const preview = calibrationImportPreview;
  if (preview.csv_text !== document.getElementById('calibImportCsv').value || JSON.stringify(preview.scope) !== JSON.stringify(calibrationImportScope())) {
    clearCalibrationImportPreview(); return;
  }
  const button = document.getElementById('calibImportCommit');
  button.disabled = true;
  try {
    const response = await fetch('/api/calibration/import', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({csv_text: preview.csv_text, scope: preview.scope, preview_token: preview.preview_token, confirmed: true})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || 'Không nhập được CSV; hãy xem trước lại.');
    clearCalibrationImportPreview();
    renderCalibration(data.report);
    document.getElementById('calibImportResults').textContent = `Đã nhập ${data.inserted} dòng. Game kiểm định không dùng tính hệ số.`;
    showToast(`Đã nhập ${data.inserted} dòng số liệu thật`);
  } catch (error) {
    clearCalibrationImportPreview();
    document.getElementById('calibImportResults').textContent = error.message;
  }
}

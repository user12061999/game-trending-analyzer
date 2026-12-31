/* Preview is read-only. Saving changes only the two rank-alert thresholds. */
let alertTuningRequest = 0;
let alertTuningPreview = null;

function resetAlertTuning() {
  alertTuningRequest++;
  if (alertTuningPreview) document.getElementById('alertTuningStatus').textContent = 'Thông số đã đổi; đối chiếu lại trước khi lưu đề xuất.';
  alertTuningPreview = null;
  document.getElementById('alertTuningApply').disabled = true;
}

async function previewAlertTuning(event) {
  event?.preventDefault();
  resetAlertTuning();
  const request = alertTuningRequest;
  const status = document.getElementById('alertTuningStatus');
  const results = document.getElementById('alertTuningResults');
  status.textContent = 'Đang đối chiếu các BXH đã lưu…';
  results.replaceChildren();
  const params = new URLSearchParams({days: document.getElementById('alertTuningDays').value,
    target_per_day: document.getElementById('alertTuningTarget').value, end_date: document.getElementById('alertTuningEnd').value});
  try {
    const response = await fetch(`/api/alerts/tuning?${params}`);
    const data = await response.json();
    if (request !== alertTuningRequest) return;
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Không đối chiếu được dữ liệu.');
    const coverage = data.coverage;
    const describe = replay => `${replay.items} mục / ${replay.messages} tin mỗi kênh; ${replay.items_per_covered_day ?? 'N/A'} mục/ngày có dữ liệu (${replay.covered_days} ngày).`;
    status.textContent = data.sufficient_data ? (data.recommendation.target_reached ? 'Có đề xuất gần mục tiêu đã chọn.' : 'Đã chọn ngưỡng gần mục tiêu nhất trong các mức thử; lịch sử chưa cho lượng mục mong muốn.') : 'Chưa đủ độ phủ để đề xuất; giữ ngưỡng hiện tại. Cần ít nhất 7 ngày và 70% ngày đối chiếu cho từng loại đang bật trên từng BXH.';
    results.innerHTML = `<p>${escHtml(data.start)} → ${escHtml(data.end)} · ${coverage.charts} BXH · ${coverage.days_with_pairs}/${data.days} ngày có cặp bảng · Độ phủ ${coverage.pair_coverage_pct ?? 'N/A'}%.</p>
      <p>Đang lưu: breakout ≥${data.current.settings.breakout_threshold} bậc, bền vững ≥${data.current.settings.sustained_min_gain} bậc trong ${data.current.settings.sustained_window_days} ngày. ${escHtml(describe(data.current))}</p>
      ${data.recommendation ? `<p class="text-emerald-300">Đề xuất: breakout ≥${data.recommendation.settings.breakout_threshold}, bền vững ≥${data.recommendation.settings.sustained_min_gain}. ${escHtml(describe(data.recommendation.replay))}</p>` : ''}
      <details><summary class="cursor-pointer">Theo ngày và độ phủ từng BXH</summary><div class="mt-2 overflow-x-auto"><table class="w-full text-left"><thead><tr><th>Ngày</th><th>Cặp BXH</th><th>Cửa sổ đủ</th><th>Breakout</th><th>Bền vững</th><th>Tin/kênh</th></tr></thead><tbody>
      ${data.current.daily.map(row => `<tr><td>${escHtml(row.date)}</td><td>${row.comparable_charts}</td><td>${row.complete_sustained_windows}</td><td>${row.breakout_items}</td><td>${row.sustained_items}</td><td>${row.messages}</td></tr>`).join('')}</tbody></table></div>
      <div class="mt-2 overflow-x-auto"><table class="w-full text-left"><thead><tr><th>Cửa hàng/quốc gia/BXH</th><th>Cặp ngày đủ</th><th>Cửa sổ bền vững đủ</th></tr></thead><tbody>
      ${coverage.by_chart.map(row => `<tr><td>${escHtml(`${row.platform}/${row.country}/${row.ranking_type}`)}</td><td>${row.days_with_pairs}/${data.days} (${row.pair_coverage_pct}%)</td><td>${row.days_with_sustained_windows}/${data.days} (${row.sustained_coverage_pct}%)</td></tr>`).join('')}</tbody></table></div>
      <p class="mt-2">Ngày BXH bị bỏ qua, kể cả kỳ khởi tạo: ${escHtml(Object.entries(coverage.excluded_chart_days_including_warmup).map(([reason, count]) => `${({unrecorded_completeness: 'không có xác nhận đầy đủ', failed_or_partial: 'nguồn lỗi hoặc bảng thiếu', inconsistent_chart: 'rank/nguồn không khớp'})[reason] || reason}: ${count}`).join(' · ') || '0')}.</p>
      <p class="mt-2">${escHtml(data.current.by_chart.map(row => `${row.platform}/${row.country}/${row.ranking_type}: ${row.breakout} breakout, ${row.sustained} bền vững`).join(' · ') || 'Chưa có mục game đủ điều kiện.')}</p></details>
      <p class="text-slate-400">${escHtml(data.note)}</p>
      <details><summary class="cursor-pointer text-amber-300">Những điểm chưa chắc chắn</summary><ul class="list-disc pl-5 mt-2 text-slate-400">${data.limitations.map(note => `<li>${escHtml(note)}</li>`).join('')}</ul></details>`;
    alertTuningPreview = data;
    document.getElementById('alertTuningApply').disabled = !data.recommendation;
  } catch (error) {
    if (request === alertTuningRequest) status.textContent = error.message;
  }
}

async function applyAlertTuning() {
  const preview = alertTuningPreview;
  const proposal = preview?.recommendation;
  if (!proposal) return;
  const button = document.getElementById('alertTuningApply');
  button.disabled = true;
  try {
    const settingsResponse = await fetch('/api/alerts/config');
    if (!settingsResponse.ok) throw new Error('Không đọc được cấu hình hiện tại; đối chiếu lại sau.');
    const latest = await settingsResponse.json();
    if (alertTuningPreview !== preview) throw new Error('Thông số đã đổi; đối chiếu lại trước khi lưu.');
    if (Object.entries(preview.current.settings).some(([key, value]) => latest[key] !== value)) {
      resetAlertTuning();
      throw new Error('Cấu hình đã đổi sau lần đối chiếu. Vui lòng đối chiếu lại.');
    }
    const response = await fetch('/api/alerts/config', {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(proposal.settings)});
    if (!response.ok) throw new Error('Không lưu được ngưỡng cảnh báo.');
    document.getElementById('alertThreshold').value = proposal.settings.breakout_threshold;
    document.getElementById('alertSustainedGain').value = proposal.settings.sustained_min_gain;
    resetAlertTuning();
    document.getElementById('alertTuningStatus').textContent = 'Đã lưu hai ngưỡng. Lần kiểm tra cảnh báo kế tiếp sẽ dùng các giá trị này.';
  } catch (error) {
    document.getElementById('alertTuningStatus').textContent = error.message;
    button.disabled = !alertTuningPreview?.recommendation;
  }
}

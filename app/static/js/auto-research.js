(() => {
  const toggle = document.getElementById('autoResearchEnabled');
  const start = document.getElementById('autoResearchStart');
  const info = document.getElementById('autoResearchInfo');
  const progress = document.getElementById('autoResearchProgress');
  const status = document.getElementById('autoResearchStatus');
  const states = {idle:'Chưa chạy', running:'Đang quét', completed:'Hoàn tất',
    stopped:'Đã dừng', interrupted:'Bị gián đoạn', failed:'Không hoàn tất'};
  let timer, lastUpdate, sequence = 0;
  async function refresh(method = 'GET') {
    const id = ++sequence;
    clearTimeout(timer);
    if (method !== 'GET') start.disabled = toggle.disabled = true;
    try {
      const params = method === 'PUT' ? `?enabled=${toggle.checked}` : '';
      const data = await intelApi('/auto-research' + params, {method});
      if (id !== sequence) return;
      const running = data.state === 'running';
      toggle.checked = Boolean(data.enabled);
      toggle.disabled = false;
      start.disabled = running || !data.enabled || data.used >= data.daily;
      info.textContent = `Top 50 hôm nay · Mọi thị trường · Ưu tiên game tăng hạng chưa phân loại · ${data.batch} game/lượt, cách ${data.interval} giây · Hôm nay ${data.used}/${data.daily} game. Chỉ quét cục bộ. Tắt để dừng sau game hiện tại.`;
      progress.max = data.total || 1;
      progress.value = data.done;
      status.textContent = [states[data.state], data.day, `${data.done}/${data.total} game`, `${data.found} có gợi ý`,
        `${data.errors} lỗi`, data.title].filter(Boolean).join(' · ');
      const changed = lastUpdate != null && lastUpdate !== data.updated;
      if (!running && changed && !document.querySelector('#designQueue select:disabled')) loadDesignRadar();
      if (!running || lastUpdate == null) lastUpdate = data.updated;
      timer = setTimeout(refresh, running ? 2000 : 30000);
    } catch {
      if (id !== sequence) return;
      status.textContent = 'Không đọc được trạng thái Auto Research. Đang chờ kết nối lại.';
      start.disabled = toggle.disabled = true;
      timer = setTimeout(refresh, 15000);
    }
  }
  toggle.onchange = () => refresh('PUT');
  start.onclick = () => refresh('POST');
  refresh();
})();

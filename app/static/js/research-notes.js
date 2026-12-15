let researchNotesController;

function resetResearchNotes() {
  researchNotesController?.abort();
  const panel = document.getElementById('gameResearchNotes');
  panel.hidden = true;
  panel.open = false;
  panel.querySelector('form').reset();
  panel.querySelector('[data-history]').replaceChildren();
  panel.querySelector('[role=status]').textContent = '';
}

function setupResearchNotes(game) {
  const panel = document.getElementById('gameResearchNotes');
  const form = panel.querySelector('form');
  const fields = form.elements;
  const submit = form.querySelector('button');
  const history = panel.querySelector('[data-history]');
  const status = panel.querySelector('[role=status]');
  const params = chartParams(game);
  params.delete('ranking_type');
  const url = `/api/intelligence/notes/${encodeURIComponent(game.game_id)}?${params}`;
  const today = new Date();
  const localDay = new Date(today.getTime() - today.getTimezoneOffset()*60000).toISOString().slice(0,10);
  const cutoff = params.get('target_date') || localDay;
  const controller = researchNotesController = new AbortController();
  const {signal} = controller;
  panel.hidden = false;
  submit.disabled = false;
  fields.observed_on.max = fields.observed_on.value = cutoff < localDay ? cutoff : localDay;
  panel.querySelector('[data-scope]').textContent = `${game.platform} · ${game.country.toUpperCase()} · Đến ${cutoff}. Ghi chú thủ công, dùng chung cho các bảng xếp hạng. Mỗi lần lưu tạo một bản mới.`;

  function prompts() {
    const marketing = fields.topic.value === 'marketing';
    form.querySelector('[data-focus]').textContent = marketing ? 'Kênh và định dạng' : 'Phiên bản và cơ chế';
    fields.focus.placeholder = marketing ? 'TikTok · video 15 giây' : 'v1.2 · Hướng dẫn đầu game';
    fields.observation.placeholder = marketing ? '3 giây đầu cho thấy gì? Quảng cáo hứa hẹn trải nghiệm nào?' : 'Người chơi làm gì, nhận thưởng khi nào? Có giống quảng cáo không?';
  }
  fields.topic.addEventListener('change', prompts, {signal});
  prompts();

  function render(notes) {
    history.replaceChildren();
    for (const [topic, title] of [['marketing','Marketing'],['design','Game Design']]) {
      const rows = notes.filter(n => n.topic === topic);
      const column = document.createElement('div');
      column.className = 'min-w-0 max-h-64 overflow-y-auto rounded-xl p-3 bg-slate-950 space-y-2';
      column.innerHTML = `<h4 class="font-bold text-cyan-200">${title} · ${rows.length}</h4>`;
      if (!rows.length) column.append('Chưa có quan sát trong kỳ.');
      rows.forEach((note, i) => {
        const item = document.createElement('details');
        item.className = 'break-words text-slate-300 space-y-1';
        item.open = i === 0;
        item.innerHTML = `<summary class="cursor-pointer text-white">${escHtml(note.observed_on)} · ${escHtml(note.focus)}</summary>
          <p class="whitespace-pre-wrap">${escHtml(note.observation)}</p>
          ${note.hypothesis ? `<p class="text-amber-200 whitespace-pre-wrap">Giả thuyết · ${escHtml(note.hypothesis)}</p>` : ''}
          ${note.source_url ? `<a class="underline text-cyan-300" target="_blank" rel="noopener noreferrer" href="${escHtml(note.source_url)}">Xem nguồn</a>` : 'Chưa đính kèm nguồn'}
          <button type="button" class="ml-3 text-indigo-200 underline">Dùng lại</button>`;
        item.querySelector('button').onclick = () => {
          for (const key of ['topic','focus','observation','source_url','hypothesis']) fields[key].value = note[key];
          fields.observed_on.value = fields.observed_on.max;
          prompts();
          fields.observation.focus();
        };
        column.append(item);
      });
      history.append(column);
    }
  }

  async function load(saved = false) {
    submit.disabled = true;
    status.textContent = 'Đang đọc nhật ký…';
    try {
      const response = await fetch(url, {signal});
      if (!response.ok) throw new Error();
      const rows = await response.json();
      if (signal.aborted) return;
      render(rows);
      status.textContent = saved ? 'Đã lưu quan sát.' : '';
    } catch {
      if (!signal.aborted) status.textContent = (saved ? 'Đã lưu. ' : '') + 'Chưa đọc được nhật ký. Đóng và mở lại mục này để thử lại.';
    } finally {
      if (!signal.aborted) submit.disabled = false;
    }
  }
  panel.addEventListener('toggle', () => {
    if (panel.open && !submit.disabled) load();
  }, {signal});
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const data = Object.fromEntries(new FormData(form));
    data.source_url ||= null;
    submit.disabled = true;
    status.textContent = 'Đang lưu…';
    try {
      const response = await fetch(url, {method:'POST', signal, headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)});
      if (signal.aborted) return;
      if (!response.ok) {
        const {detail} = await response.json();
        throw new Error(typeof detail === 'string' ? detail : 'Kiểm tra nội dung và đường dẫn HTTP hoặc HTTPS.');
      }
      for (const key of ['focus','observation','source_url','hypothesis']) fields[key].value = '';
      await load(true);
    } catch (error) {
      if (!signal.aborted) {
        status.textContent = error.message;
        submit.disabled = false;
      }
    }
  }, {signal});
}

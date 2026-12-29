const prototypeGdd = (function createPrototypeGdd() {
  function render(host, idea, data, onSaved) {
    const key = `prototype.gdd.v1.${idea.id}.${idea.created_at}.${idea.mechanic}.${data.plan_version ?? 'draft'}`;
    host.innerHTML = `<div class="flex flex-wrap items-center justify-between gap-2">
        <h5 class="text-white text-sm font-bold">${escHtml(data.title)}</h5>
        <button type="button" data-download class="rounded-lg bg-teal-700 hover:bg-teal-600 px-3 py-2 text-white">Tải GDD và công việc .md</button></div>
      <div data-unity class="rounded-lg border border-indigo-700/60 bg-slate-950/60 p-3 space-y-2"></div>
      <div class="flex flex-wrap gap-2" role="group" aria-label="Nội dung tài liệu">
        <button type="button" data-design class="rounded-lg px-3 py-2">Thiết kế game</button>
        <button type="button" data-work class="rounded-lg px-3 py-2"></button></div>
      <div data-sections class="space-y-3">${data.sections.map(section => `
        <section class="space-y-1"><h6 class="font-semibold text-teal-200">${escHtml(section.title)}</h6>
          ${section.lines.map(line => `<p class="whitespace-pre-wrap">${escHtml(line)}</p>`).join('')}</section>`).join('')}
      </div>
      <div data-tasks class="space-y-2" hidden>
        <p class="text-slate-400">P0 cần cho bản chơi thử. P1 làm sau khi vòng chơi chính hoạt động.</p>
        <p role="status" class="text-amber-200">Tiến độ chỉ lưu trên trình duyệt này, theo từng ý tưởng và vòng thử.</p>
        ${data.tasks.map(task => `<label class="flex gap-2 items-start p-2 rounded-lg bg-slate-950/60 cursor-pointer">
          <input type="checkbox" class="mt-1 accent-teal-400" value="${escHtml(task.key)}">
          <span><b class="text-white">${escHtml(task.priority)} · ${escHtml(task.title)}</b>
          <span class="block mt-1">${escHtml(task.check)}</span></span></label>`).join('')}
      </div>`;
    prototypeUnity.attach(host.querySelector('[data-unity]'), idea, data, onSaved);
    const design = host.querySelector('[data-design]');
    const work = host.querySelector('[data-work]');
    const tasks = host.querySelector('[data-tasks]');
    const boxes = [...tasks.querySelectorAll('input')];
    function showTasks(show) {
      tasks.hidden = !show;
      host.querySelector('[data-sections]').hidden = show;
      for (const button of [work, design]) {
        const selected = (button === work) === show;
        button.setAttribute('aria-pressed', String(selected));
        button.classList.toggle('bg-teal-800', selected);
        button.classList.toggle('bg-slate-800', !selected);
      }
    }
    design.onclick = () => showTasks(false);
    work.onclick = () => showTasks(true);
    showTasks(false);

    function unavailable() {
      tasks.querySelector('[role=status]').textContent = 'Không thể lưu tiến độ trên trình duyệt. Hãy tải bản Markdown trước khi chuyển vòng.';
    }
    function progress() {
      const done = boxes.filter(b => b.checked).map(b => b.value);
      work.textContent = `Công việc Unity · ${done.length}/${boxes.length}`;
      return done;
    }
    try {
      const saved = JSON.parse(localStorage.getItem(key) || '[]');
      if (Array.isArray(saved)) boxes.forEach(b => b.checked = saved.includes(b.value));
    } catch { unavailable(); }
    progress();
    tasks.onchange = () => {
      const done = progress();
      try { localStorage.setItem(key, JSON.stringify(done)); } catch { unavailable(); }
    };
    host.querySelector('[data-download]').onclick = () => {
      // Only the generator emits line-leading checklist markers, in task order.
      let index = 0;
      const markdown = data.markdown.replace(/^- \[ \] /gm, () => boxes[index++].checked ? '- [x] ' : '- [ ] ');
      const url = URL.createObjectURL(new Blob([markdown], {type:'text/markdown;charset=utf-8'}));
      const link = document.createElement('a');
      link.href = url;
      link.download = data.filename;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
  }

  function attach(panel, idea, field, onSaved) {
    const rounds = idea.rounds;
    panel.innerHTML = `<summary class="cursor-pointer font-semibold text-teal-200">Tài liệu thiết kế (GDD) và công việc Unity${rounds.length ? '' : ' · Bản nháp'}</summary>
      <label ${rounds.length > 1 ? '' : 'hidden'}>Vòng thử trong tài liệu<select class="${field}"></select></label>
      <p data-message role="status" class="text-amber-200"></p>
      <div data-document class="space-y-3"></div>`;
    const select = panel.querySelector('select');
    const message = panel.querySelector('[data-message]');
    const host = panel.querySelector('[data-document]');
    for (let i = rounds.length - 1; i >= 0; i--) {
      const row = rounds[i];
      select.add(new Option(`Vòng ${i+1} · v${row.plan_version} · ${row.runs} ván`, row.plan_version));
    }
    let request = 0;
    async function load() {
      const token = ++request;
      if (!panel.open || !panel.isConnected) return;
      const row = rounds.find(r => r.plan_version === Number(select.value));
      const query = row ? `?plan_version=${row.plan_version}` : '';
      host.replaceChildren();
      message.textContent = 'Đang tạo tài liệu từ sổ…';
      try {
        const data = await intelApi(`/ideas/${idea.id}/gdd${query}`, {cache:'no-store'});
        if (request !== token || !panel.isConnected) return;
        if (data.idea_version !== idea.version || data.plan_version !== (row?.plan_version ?? null) || data.revision !== (row?.revision ?? 0)) {
          message.textContent = 'Sổ đã thay đổi. Bấm “Tải lại sổ” để mở tài liệu mới nhất.';
          return;
        }
        message.textContent = '';
        render(host, idea, data, onSaved);
      } catch (error) {
        if (request === token) message.textContent = `Chưa tạo được tài liệu. ${error.message} Đóng rồi mở lại để thử lại.`;
      }
    }
    panel.ontoggle = load;
    select.onchange = load;
    return version => { if (version === Number(select.value)) load(); };
  }

  return {attach};
})();

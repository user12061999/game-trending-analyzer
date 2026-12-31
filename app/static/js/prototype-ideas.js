const prototypeIdeas = (function createPrototypeIdeas() {
  const board = document.getElementById('prototypeIdeas');
  const list = document.getElementById('ideaList');
  const detail = document.getElementById('ideaDetail');
  const filter = document.getElementById('ideaFilter');
  const status = document.getElementById('ideaStatus');
  const stages = {idea:'Ý tưởng', prototype:'Đã chọn prototype', playtest:'Đã chơi thử', continue:'Tiếp tục', stop:'Dừng'};
  const signals = {all:'Mọi tín hiệu', early:'Xu hướng sớm', multi:'Nhiều thị trường', steady:'Tăng liên tiếp', surge:'Tăng mạnh', entry:'Vào Top 50'};
  const field = 'block mt-1 w-full min-w-0 bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white';
  const primary = 'rounded-lg px-3 py-2 bg-teal-700 hover:bg-teal-600 text-white font-semibold disabled:opacity-50';
  let ideas = null, active = null, request = 0;

  // A successful write already returns the complete journal. Keep the form
  // and sidebar in sync even if the next network request would fail.
  function showIdea(idea, message) {
    active = idea;
    if (filter.value && filter.value !== idea.stage) filter.value = '';
    const {history, snapshot, rounds, ...summary} = idea;
    ideas = [summary, ...ideas.filter(i => i.id !== idea.id)];
    renderList();
    renderDetail(idea);
    prototypePerformance.refresh();
    status.textContent = message;
  }

  function scope(idea) {
    return `${idea.target_date} · ${idea.country.toUpperCase() || 'Mọi thị trường'} · ${signals[idea.signal]}${idea.curated_only ? ' · Chỉ nhãn đã duyệt' : ''}`;
  }

  function openBoard() {
    board.open = true;
    board.scrollIntoView({block:'start'});
  }

  function saveButton(item, context) {
    const button = document.createElement('button');
    button.className = primary;
    button.textContent = 'Lưu ý tưởng';
    button.onclick = async () => {
      button.disabled = true;
      try {
        const body = {...context, mechanic:item.mechanic, displayed:item};
        const {idea, created} = await intelApi('/ideas', intelJson('POST', body));
        filter.value = '';
        const message = created ? 'Đã lưu ý tưởng và dữ liệu Radar tại thời điểm chọn.' : 'Đã mở ý tưởng đã lưu. Dữ liệu gốc được giữ nguyên.';
        if (!ideas) await refresh(idea.id, message);
        else {
          request++;
          showIdea(idea, message);
        }
        openBoard();
      } catch (error) { showToast(error.message); }
      finally { button.disabled = false; }
    };
    return button;
  }

  function renderList() {
    const selected = filter.value;
    filter.replaceChildren(new Option(`Tất cả (${ideas.length})`, ''));
    for (const [key, label] of Object.entries(stages)) {
      filter.add(new Option(`${label} (${ideas.filter(i => i.stage === key).length})`, key));
    }
    filter.value = selected;
    const visible = ideas.filter(i => !selected || i.stage === selected);
    list.replaceChildren();
    for (const idea of visible) {
      const button = document.createElement('button');
      const current = idea.id === active?.id;
      button.setAttribute('aria-pressed', String(current));
      button.className = 'block w-full text-left rounded-lg p-3 border ' + (current ? 'border-teal-500 bg-teal-950/60' : 'border-slate-800 bg-slate-900 hover:border-slate-600');
      button.innerHTML = `<span class="flex gap-2 justify-between flex-wrap"><b class="text-white">${escHtml(idea.mechanic)}</b><span class="text-teal-200">${stages[idea.stage]}</span></span>
        <span class="text-slate-400">${escHtml(scope(idea))}</span>`;
      button.onclick = () => select(idea.id);
      list.append(button);
    }
    if (!visible.length) list.textContent = ideas.length ? 'Chưa có ý tưởng ở giai đoạn này.' : 'Bấm “Lưu ý tưởng” trên một nhóm trong Radar để bắt đầu.';
    return visible;
  }

  async function select(id, message = '') {
    const token = ++request;
    detail.replaceChildren();
    active = null;
    status.textContent = id ? 'Đang mở ý tưởng…' : '';
    if (!id) return;
    try {
      const idea = await intelApi(`/ideas/${id}`);
      if (token !== request) return;
      active = idea;
      renderList();
      renderDetail(idea);
      status.textContent = message;
    } catch (error) {
      if (token === request) status.textContent = error.message;
    }
  }

  async function refresh(id, message = '') {
    const token = ++request;
    prototypePerformance.refresh();
    status.textContent = 'Đang đọc sổ…';
    try {
      const rows = await intelApi('/ideas');
      if (token !== request) return;
      ideas = rows;
      const visible = renderList();
      await select(visible.some(i => i.id === id) ? id : visible[0]?.id, message);
    } catch (error) {
      if (token === request) status.textContent = `${message} ${error.message}`;
    }
  }

  function criterion(plan) {
    return `${plan.metric} ${plan.direction === 'gte' ? '≥' : '≤'} ${plan.target}`;
  }

  function historyRows(history) {
    let round = 0;
    return history.map(event => {
      let description;
      if (event.kind === 'prototype') {
        round++;
        description = `${event.hypothesis} · ${criterion(event)} · ${event.effort} ngày công`;
      } else if (event.kind === 'playtest') {
        description = `${event.variant} · ${event.runs} ván · ${event.value} · ${event.met ? 'Đạt' : 'Chưa đạt'} ${event.notes}`;
      } else description = event.reason;
      const time = new Date(event.created_at.replace(' ', 'T') + 'Z').toLocaleString('vi-VN');
      return `<li class="border-t border-slate-800 py-2"><span class="text-slate-400">${time}${round ? ` · Vòng ${round}` : ''}</span>
        <b class="text-white"> · ${stages[event.kind]}</b><p class="whitespace-pre-wrap">${escHtml(description)}</p></li>`;
    }).reverse().join('');
  }

  function planForm(snapshot, plan) {
    return `<details class="space-y-2" ${plan ? '' : 'open'}>
      <summary class="cursor-pointer text-teal-200 font-semibold">${plan ? 'Bắt đầu vòng thử mới' : 'Chọn prototype để thử'}</summary>
      <form data-kind="prototype" class="space-y-3">
        <label class="block">Giả thuyết và phạm vi thử nghiệm<textarea name="hypothesis" required maxlength="1000" rows="2" class="${field}">${escHtml(plan?.hypothesis ?? snapshot.experiment)}</textarea></label>
        <label class="block">Chỉ số kèm đơn vị<input name="metric" required maxlength="180" class="${field}" value="${escHtml(plan?.metric ?? snapshot.metric)}"></label>
        <div class="grid sm:grid-cols-2 gap-2">
          <label>Điều kiện đạt<select name="direction" class="${field}"><option value="gte">Tối thiểu (≥)</option><option value="lte" ${plan?.direction === 'lte' ? 'selected' : ''}>Tối đa (≤)</option></select></label>
          <label>Ngưỡng mục tiêu<input type="number" required name="target" step="any" class="${field}" value="${plan?.target ?? ''}"></label>
          <label>Ngày công dự kiến<input type="number" required name="effort" min="1" max="3650" class="${field}" value="${plan?.effort ?? snapshot.effort ?? ''}"></label>
          <label>Chi phí dự kiến (USD, tùy chọn)<input type="number" name="planned_cost" min="0" max="999999999.99" step="0.01" class="${field}"></label>
        </div>
        ${plan ? '<p class="text-amber-200">Kết quả cũ vẫn còn trong lịch sử. Vòng mới cần kết quả riêng.</p>' : ''}
        <button class="${primary}">${plan ? 'Tạo vòng mới' : 'Chọn prototype'}</button>
      </form></details>`;
  }

  function results(plan, tests, closed) {
    return `<div class="rounded-xl bg-slate-900 p-3 space-y-2">
      <p class="whitespace-pre-wrap text-white">${escHtml(plan.hypothesis)}</p>
      <p class="text-indigo-200">${escHtml(criterion(plan))} · ${plan.effort} ngày công</p>
      ${tests.map(t => `<div class="border-t border-slate-700 pt-2"><b>${escHtml(t.variant)}</b> · ${t.runs} ván · Kết quả <b>${t.value}</b>
        <span class="${t.met ? 'text-teal-300' : 'text-amber-300'}"> · ${t.met ? 'Đạt ngưỡng' : 'Chưa đạt ngưỡng'}</span>
        <p class="whitespace-pre-wrap text-slate-400">${escHtml(t.notes)}</p></div>`).join('')}
      ${closed ? '' : `<form data-kind="playtest" class="space-y-2 border-t border-slate-700 pt-3">
        <b>Ghi kết quả chơi thử thực tế</b>
        <div class="grid sm:grid-cols-3 gap-2">
          <label>Phiên bản<input name="variant" required maxlength="80" placeholder="Ví dụ A hoặc B" class="${field}"></label>
          <label>Số ván<input type="number" name="runs" required min="1" max="1000000" class="${field}"></label>
          <label>Giá trị đo được<input type="number" required name="value" step="any" class="${field}"></label>
        </div>
        <label class="block">Ghi chú quan sát (tùy chọn)<textarea name="notes" rows="2" maxlength="1500" class="${field}"></textarea></label>
        <button class="${primary}">Lưu kết quả</button>
      </form>`}
    </div>`;
  }

  function renderDetail(idea) {
    const previousGdd = detail.querySelector('[data-gdd]');
    const reopenGdd = previousGdd?.open && previousGdd.dataset.gdd === String(idea.id);
    const s = idea.snapshot;
    const plans = idea.history.filter(e => e.kind === 'prototype');
    const plan = plans.at(-1);
    const tests = plan ? idea.history.filter(e => e.kind === 'playtest' && e.version > plan.version) : [];
    const closed = ['continue','stop'].includes(idea.stage);
    detail.innerHTML = `<div class="flex items-center flex-wrap justify-between gap-2">
        <h4 class="text-white font-bold text-base">${escHtml(idea.mechanic)}${plan ? ` · Vòng ${plans.length}` : ''}</h4>
        <span class="rounded-full px-3 py-1 text-teal-200 bg-teal-900/50">${stages[idea.stage]}</span></div>
      <p>${escHtml(scope(idea))} · ${s.team ? 'Ưu tiên theo đội' : 'Radar'} ${s.priority_score ?? s.score}/100 · Tin cậy ${s.score_breakdown.evidence}/25 · Ngân sách ban đầu ${s.capacity} ngày công</p>
      <details class="space-y-2 rounded-lg p-3 bg-slate-900/70" ${plan ? '' : 'open'}>
        <summary class="cursor-pointer text-indigo-200">Dữ liệu Radar khi lưu · ${escHtml(s.decision)}</summary>
        ${prototypePerformance.teamSummary(s)}
        <p>${escHtml(s.next_step)}</p>
        <p>${escHtml(s.experiment)}</p><p>Unity · ${escHtml(s.loop)}. ${escHtml(s.scope)}</p>
        ${s.five_day_plan ? radarPlanHtml(s) : ''}
        ${s.rank_dates ? radarEvidenceHtml(s) : `<p>${s.count}/${s.total} game thuộc nhóm · ${s.curated} đã duyệt</p>
          <div data-sources class="space-y-1"></div>`}
        <button data-demo class="rounded-lg bg-slate-800 px-3 py-2 text-indigo-200">Chơi mẫu tham khảo</button>
        <p class="text-slate-400">Mẫu của game dẫn đầu dùng để tham khảo. Sổ chỉ ghi kết quả prototype bạn nhập.</p>
      </details>
      <details data-gdd="${idea.id}" class="rounded-lg border border-teal-800 p-3 bg-slate-900/70 space-y-3"></details>
      ${plan ? results(plan, tests, closed) : ''}
      <div data-actuals></div>
      ${closed ? `<p class="whitespace-pre-wrap rounded-lg bg-indigo-950 p-3"><b>${stages[idea.stage]}</b> · ${escHtml(idea.history.at(-1).reason)}</p>` : ''}
      ${planForm(s, plan)}
      ${closed ? '' : `<details class="space-y-2" ${tests.length ? 'open' : ''}>
        <summary class="cursor-pointer text-indigo-200 font-semibold">${tests.length ? 'Quyết định sau khi chơi thử' : 'Dừng sớm và ghi lý do'}</summary>
        <form data-kind="decision" class="space-y-2">
          <label class="block">Lý do quyết định<textarea name="reason" required rows="2" maxlength="1500" class="${field}"></textarea></label>
          <div class="flex gap-2">${tests.length ? `<button value="continue" class="${primary}">Tiếp tục</button>` : ''}
            <button value="stop" class="rounded-lg px-3 py-2 border border-rose-800 text-rose-200">Dừng</button></div>
        </form></details>`}
      <details class="space-y-2"><summary class="cursor-pointer text-slate-400">Lịch sử · ${idea.history.length} cập nhật</summary>
        <ol>${historyRows(idea.history)}</ol></details>`;
    for (const button of detail.querySelectorAll('[data-radar-ref]')) {
      const game = s.references[button.dataset.radarRef];
      button.onclick = () => openGameModal(game.game_id, {...game, target_date:idea.target_date});
    }
    // Older ideas only stored the current rank. Keep those links without inventing a history.
    if (!s.rank_dates) {
      const sources = detail.querySelector('[data-sources]');
      for (const game of s.references) {
        const row = document.createElement('p');
        const link = designSource({...game, target_date:idea.target_date});
        if (game.entry) link.textContent = link.textContent.replace('thiếu hạng hôm trước', 'vào Top 50');
        row.append(link, ` · ${game.basis}`);
        sources.append(row);
      }
    }
    const lead = s.references[0];
    detail.querySelector('[data-demo]').onclick = () => openGameModal(lead.game_id, {...lead, target_date:idea.target_date}, true);
    for (const form of detail.querySelectorAll('form')) form.onsubmit = event => submit(event, idea);
    const gdd = detail.querySelector('[data-gdd]');
    const refreshGdd = prototypeGdd.attach(gdd, idea, field, updated => {
      refreshTeamRadar();
      if (active !== idea) return;
      request++;
      showIdea(updated, 'Đã lưu kết quả Unity vào vòng đang thử.');
    });
    if (reopenGdd) gdd.open = true;
    if (plan) prototypePerformance.attach(detail.querySelector('[data-actuals]'), idea, field, primary, refreshGdd);
  }

  async function submit(event, idea) {
    event.preventDefault();
    const form = event.currentTarget;
    const kind = form.dataset.kind === 'decision' ? event.submitter?.value : form.dataset.kind;
    if (!kind || idea !== active) return;
    const payload = {version:idea.version, kind, ...Object.fromEntries(new FormData(form))};
    if (payload.planned_cost === '') delete payload.planned_cost;
    const buttons = detail.querySelectorAll('form button');
    buttons.forEach(b => b.disabled = true);
    status.textContent = 'Đang lưu…';
    try {
      const updated = await intelApi(`/ideas/${idea.id}/events`, intelJson('POST', payload));
      if (kind === 'playtest') refreshTeamRadar();
      if (active !== idea) return;
      request++;
      showIdea(updated, `Đã lưu · ${stages[updated.stage]}`);
    } catch (error) {
      if (active === idea) status.textContent = error.message;
    } finally { buttons.forEach(b => b.disabled = false); }
  }

  document.getElementById('openIdeas').onclick = openBoard;
  document.getElementById('reloadIdeas').onclick = () => {
    refresh(active?.id);
    refreshTeamRadar();
  };
  board.ontoggle = () => { if (board.open && !ideas) refresh(); };
  filter.onchange = () => select(renderList()[0]?.id);
  return {saveButton};
})();

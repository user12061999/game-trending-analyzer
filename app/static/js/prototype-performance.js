const prototypePerformance = (function createPrototypePerformance() {
  const panel = document.getElementById('prototypePerformance');
  const report = document.getElementById('performanceReport');
  const format = new Intl.NumberFormat('vi-VN', {maximumFractionDigits:2});
  const number = value => value == null ? '—' : format.format(value);
  const signed = value => (value > 0 ? '+' : '') + number(value);
  let generation = 0;

  // Radar and saved ideas render the same evidence, including the limits in effect when saved.
  function teamSummary({team, score, priority_score}) {
    if (!team) return '';
    const {kpi, effort, cost, minimum, ideas, base_rank, rank} = team;
    if (!kpi.count) {
      const budget = cost ? ` · Giới hạn ${number(cost.limit)} USD` : '';
      return `<p class="text-slate-400" data-team>Chưa có vòng đo KPI cho cơ chế này. Giữ điểm gốc${budget}.</p>`;
    }
    const factor = (label, data) => {
      const points = data.count < minimum ? 'chưa đủ mẫu' : `${signed(data.points)} điểm`;
      const ratio = data.count ? `${data.hits}/${data.count} vòng` : 'chưa ghi';
      return `<li>${label} · ${ratio}${data.count ? ` · ${points}` : ''}</li>`;
    };
    const delta = priority_score - score;
    const color = delta < 0 ? 'text-amber-200' : 'text-teal-200';
    const position = base_rank === rank ? `Giữ hạng ${rank}` : `Hạng ${base_rank} → ${rank}`;
    const cap = delta === team.points ? '' : ' · Đã giới hạn điểm trong khoảng 0–100';
    const more = kpi.count < minimum ? ` · Cần thêm ${minimum - kpi.count} vòng để tính điểm` : '';
    return `<div class="rounded-lg bg-slate-950/60 p-3 tabular-nums" data-team>
      <b class="${color}">Gốc ${score}/100 → Ưu tiên ${priority_score}/100 (${signed(delta)}) · ${position}${cap}</b>
      <p class="text-slate-400">${kpi.count} vòng đã đo từ ${ideas} ý tưởng${more}</p>
      <ul>${factor('Đạt KPI', kpi)}
        ${factor(`Trong ${number(effort.limit)} ngày công`, effort)}
        ${cost ? factor(`Trong ${number(cost.limit)} USD`, cost) : ''}</ul>
    </div>`;
  }

  function difference(pair, unit) {
    if (pair.delta == null) return '<span class="text-slate-400">Chưa đủ số liệu</span>';
    const color = pair.delta > 0 ? 'text-amber-200' : 'text-teal-300';
    const small = pair.delta_pct === 0 && pair.delta !== 0;
    const percent = pair.delta_pct == null ? '' : small ? ' (dưới 0,1%)' : ` (${signed(pair.delta_pct)}%)`;
    return `<span class="${color}">${signed(pair.delta)} ${unit}${percent}</span>`;
  }

  function comparison(pair, unit) {
    if (pair.paired === 0) return '<span class="text-slate-400">Chưa có cặp số liệu</span>';
    return `<div>${number(pair.planned)} → ${number(pair.actual)} ${unit}</div>${difference(pair, unit)}
      <div class="text-slate-400">${pair.paired} vòng · ${pair.over} vượt dự kiến</div>`;
  }

  function rate(row) {
    if (!row.tested) return 'Chưa đo';
    return `${row.met}/${row.tested} vòng · ${number(row.rate)}%`;
  }

  function render({total, items}) {
    if (!total.rounds) {
      report.textContent = 'Chưa có vòng thử. Chọn một prototype trong sổ để bắt đầu theo dõi.';
      return;
    }
    report.innerHTML = `<div class="grid gap-2 sm:grid-cols-3 tabular-nums">
      <div class="rounded-lg p-3 bg-slate-950/70"><p class="text-slate-400">Đạt KPI · ${total.ideas} ý tưởng</p>
        <b class="text-white text-base">${rate(total)}</b><p>${total.rounds - total.tested} vòng chưa đo · ${number(total.runs)} ván</p></div>
      <div class="rounded-lg p-3 bg-slate-950/70"><p class="text-slate-400">Ngày công dự kiến → thực tế</p>${comparison(total.effort, 'ngày công')}</div>
      <div class="rounded-lg p-3 bg-slate-950/70"><p class="text-slate-400">Chi phí dự kiến → thực tế</p>${comparison(total.cost, 'USD')}</div>
    </div>
    <div class="overflow-x-auto"><table class="w-full text-left tabular-nums whitespace-nowrap">
      <caption class="text-left text-slate-400 pb-2">Xếp theo tỷ lệ đạt KPI, sau đó theo số vòng đã đo</caption>
      <thead class="text-slate-300"><tr>${['Cơ chế','Đạt / đã đo','Ngày công','Chi phí (USD)'].map(label => `<th scope="col" class="py-2 pr-4">${label}</th>`).join('')}</tr></thead>
      <tbody>${items.map(row => `<tr class="border-t border-slate-700">
        <th scope="row" class="py-2 pr-4 text-white">${escHtml(row.mechanic)}<span class="block text-slate-400 font-normal">${row.rounds} vòng · ${number(row.runs)} ván</span></th>
        <td class="py-2 pr-4">${rate(row)}${row.tested ? `<div class="mt-1 h-1.5 rounded bg-slate-700"><div class="h-full rounded bg-teal-400" style="width:${row.rate}%"></div></div>` : ''}</td>
        <td class="py-2 pr-4">${comparison(row.effort, 'ngày công')}</td><td class="py-2">${comparison(row.cost, 'USD')}</td>
      </tr>`).join('')}</tbody></table></div>`;
  }

  async function refresh() {
    const token = ++generation;
    if (!panel.open) return;
    try {
      const data = await intelApi('/ideas/performance');
      if (token === generation) render(data);
    } catch (error) {
      if (token === generation) report.textContent = `Chưa tải được báo cáo. ${error.message}`;
    }
  }
  panel.ontoggle = refresh;

  function attach(host, idea, field, primary, refreshGdd) {
    const container = document.createElement('details');
    container.className = 'rounded-lg border border-slate-700 p-3 space-y-3';
    container.innerHTML = `<summary class="cursor-pointer font-semibold text-teal-200">Ngày công và chi phí thực tế</summary>
      <p class="text-slate-400">Nhập tổng của cả vòng, gồm mọi phiên bản. Để trống khi chưa có số liệu. Lưu ô trống sẽ xóa giá trị tương ứng khỏi báo cáo.</p>
      <label class="block">Vòng thử<select class="${field}"></select></label>
      <form data-kind="actuals" class="space-y-2">
        <div class="grid gap-3 sm:grid-cols-2">
          <label>Ngày công thực tế<input type="number" min="0" max="999999" step="0.01" name="actual_effort" class="${field}"></label>
          <label>Chi phí thực tế (USD)<input type="number" min="0" max="999999999.99" step="0.01" name="actual_cost" class="${field}"></label>
        </div>
        <button class="${primary}">Lưu chi phí</button> <span role="status" class="text-amber-200"></span>
      </form><div data-variance class="space-y-1 tabular-nums"></div>`;
    host.append(container);
    const select = container.querySelector('select');
    const form = container.querySelector('form');
    const status = form.querySelector('[role=status]');
    const summary = container.querySelector('summary');
    const plans = idea.history.filter(e => e.kind === 'prototype');
    const rounds = idea.rounds;
    for (let i=rounds.length-1; i>=0; i--) {
      select.add(new Option(`Vòng ${i+1} · ${plans[i].metric} · ${rounds[i].runs} ván`, i));
    }
    function showRound(message = '') {
      const row = rounds[select.value];
      const label = row.met == null ? 'Chưa đo KPI' : row.met ? 'Đạt KPI' : 'Chưa đạt KPI';
      summary.textContent = `Ngày công và chi phí thực tế · Vòng ${Number(select.value)+1} · ${label}`;
      form.elements.actual_effort.value = row.effort.actual ?? '';
      form.elements.actual_cost.value = row.cost.actual ?? '';
      container.querySelector('[data-variance]').innerHTML = [['Ngày công',row.effort,'ngày công'],['Chi phí (USD)',row.cost,'USD']].map(([name,pair,unit]) =>
        `<p>${name} · Dự kiến ${number(pair.planned)} → thực tế ${number(pair.actual)} · ${difference(pair, unit)}</p>`).join('');
      status.textContent = message;
    }
    select.onchange = () => showRound();
    showRound();
    form.onsubmit = async event => {
      event.preventDefault();
      const index = select.value;
      const row = rounds[index];
      const payload = {revision:row.revision, actual_effort:form.elements.actual_effort.value || null,
        actual_cost:form.elements.actual_cost.value || null};
      const controls = host.parentElement.querySelectorAll('form button, [data-actuals] input, [data-actuals] select');
      controls.forEach(el => el.disabled = true);
      status.textContent = 'Đang lưu…';
      try {
        rounds[index] = await intelApi(`/ideas/${idea.id}/actuals/${row.plan_version}`, intelJson('PUT', payload));
        showRound('Đã lưu chi phí.');
        refreshGdd(row.plan_version);
        refresh();
        refreshTeamRadar();
      } catch (error) { status.textContent = error.message; }
      finally { controls.forEach(el => el.disabled = false); }
    };
  }

  return {attach, refresh, teamSummary};
})();

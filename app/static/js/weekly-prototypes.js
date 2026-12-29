const prototypeWeek = (function createPrototypeWeek() {
  document.getElementById('openPrototypeWeek').onclick = () => {
    document.getElementById('reportPeriod').value = 'prototypes';
    switchTab('report');
    document.getElementById('tabContent-report').scrollIntoView({block:'start'});
  };

  function openRadar(item) {
    if (item) {
      document.getElementById('targetDate').value = item.last_signal;
      document.getElementById('pickMechanic').value = item.mechanic;
    }
    switchTab('overview');
    document.getElementById('researchHeading').scrollIntoView({block:'start'});
  }

  function timeline(days, scores) {
    const points = new Map(scores.map(s => [s.date, s.points]));
    return days.map(day => {
      const score = points.get(day.date);
      const gap = !day.games || day.missing_previous;
      const value = score ?? (gap ? '—' : '·');
      const note = !day.games ? 'Thiếu bảng' : day.missing_previous ? 'Thiếu mốc hôm trước'
        : score == null ? 'Không có tín hiệu' : `${score} điểm`;
      const style = score == null ? 'bg-slate-950/60 text-slate-400' : 'bg-teal-950 text-teal-200';
      return `<li class="rounded-lg py-1 ${style}" title="${day.date} · ${note}" aria-label="${day.date} · ${note}">
        <small>${day.date.slice(8)}/${day.date.slice(5,7)}</small><b class="block text-sm">${value}</b></li>`;
    }).join('');
  }

  function render(container, data) {
    container.innerHTML = `<div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-lg font-semibold text-white">Đề xuất prototype Unity · ${data.start} → ${data.end}</h2>
        <button class="rounded-lg px-3 py-2 bg-slate-800 text-teal-200 text-xs">Chỉnh bộ lọc và ngân sách Radar</button></div>
      <div class="mt-3 text-xs leading-relaxed text-slate-300 space-y-1" data-summary></div>
      <div class="mt-4 grid gap-4 xl:grid-cols-3" data-items></div>`;
    container.querySelector('button').onclick = () => openRadar();
    const summary = container.querySelector('[data-summary]');
    for (const line of data.summary) {
      const p = document.createElement('p');
      p.textContent = line;
      summary.append(p);
    }
    if (!data.items.length) return;
    const legend = document.createElement('p');
    legend.className = 'text-slate-400 pt-2';
    legend.textContent = `Hiển thị ${data.items.length}/${data.eligible} cơ chế. Dấu “—” chỉ ngày thiếu dữ liệu đối chiếu. Dấu “·” chỉ ngày không có tín hiệu cho cơ chế đó.`;
    summary.append(legend);
    const list = container.querySelector('[data-items]');
    data.items.forEach((item, index) => {
      const {card, last_signal: day} = item;
      const lead = card.references[0];
      const effort = card.effort == null ? `Chưa ước tính · Tối đa ${data.capacity} ngày công`
        : `${card.effort}/${data.capacity} ngày công · ${card.effort_source === 'mechanic' ? 'Theo cơ chế' : 'Theo game dẫn đầu'}`;
      const article = document.createElement('article');
      article.className = 'min-w-0 rounded-xl border border-slate-700 bg-slate-900 p-4 space-y-3 text-xs leading-relaxed break-words';
      article.innerHTML = `<h3 class="flex flex-wrap justify-between items-center gap-2 text-base text-white font-bold">
          <span>${index + 1}. ${escHtml(item.mechanic)}</span><span class="text-teal-300">${item.points} điểm tuần</span></h3>
        <p>${item.scores.length} ngày có tín hiệu · Điểm Radar theo ngày</p>
        <ol class="grid grid-cols-7 text-center gap-1 tabular-nums">${timeline(data.days, item.scores)}</ol>
        <div class="rounded-lg bg-slate-950/60 p-3"><b class="text-amber-200">${day} · ${escHtml(card.decision)}</b>
          <p>${escHtml(card.next_step)}</p></div>
        <p><b class="text-teal-200">Thử nghiệm</b> · ${escHtml(card.experiment)}</p>
        <p><b class="text-teal-200">Unity</b> · ${escHtml(card.loop)}. ${escHtml(card.scope)}</p>
        <p><b class="text-teal-200">Ước tính</b> · ${effort}</p>
        <p><b class="text-teal-200">KPI cần đo</b> · ${escHtml(card.metric)}</p>
        ${prototypePerformance.teamSummary(card)}
        <div class="pt-2 border-t border-slate-700" data-source><p class="text-slate-400">Game tham khảo · ${escHtml(lead.basis)}</p></div>
        <button class="rounded-lg bg-teal-800 text-white px-3 py-2" data-radar>Mở Radar ngày ${day} · ${escHtml(item.mechanic)}</button>`;
      const link = designSource({...lead, target_date:day});
      if (lead.entry) link.textContent = link.textContent.replace('thiếu hạng hôm trước', 'vào Top 50');
      article.querySelector('[data-source]').append(link);
      article.querySelector('[data-radar]').onclick = () => openRadar(item);
      list.append(article);
    });
  }

  function download(data) {
    const url = URL.createObjectURL(new Blob([data.markdown], {type:'text/markdown;charset=utf-8'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = `prototype-${data.start}-${data.end}.md`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return {render, download};
})();

/* Radar cards and saved ideas share the same dated evidence and proposed schedule. */
function radarGrowth(rising, compared) {
  return compared ? `${rising}/${compared}` : 'Thiếu mốc';
}

function radarEvidenceHtml(card) {
  const {density, rank_dates: dates} = card;
  const daily = radarGrowth(card.rising, card.compared);
  const weekly = radarGrowth(card.week_rising, card.week_compared);
  const platforms = {mobile_appstore:'iOS', mobile_googleplay:'Android', pc_steam:'Steam'};
  const charts = {top_free:'Miễn phí', top_grossing:'Doanh thu', most_played:'Chơi nhiều',
    external_top_free:'Miễn phí (nguồn ngoài)', external_top_grossing:'Doanh thu (nguồn ngoài)'};
  const games = card.references.map((game, index) => {
    const ranks = [game.week_rank, ...game.ranks];
    const market = `${platforms[game.platform] || game.platform} · ${game.country.toUpperCase()} · ${charts[game.ranking_type] || game.ranking_type}`;
    const change = game.entry ? 'Vào Top 50' : `Tăng ${game.gain} bậc`;
    const week = game.week_rank == null ? 'Thiếu mốc tuần' : game.week_rank === game.rank ? 'Không đổi sau 7 ngày'
      : `${game.week_rank > game.rank ? 'Tăng' : 'Giảm'} ${Math.abs(game.week_rank - game.rank)} bậc sau 7 ngày`;
    return `<li class="space-y-1.5 border-t border-slate-700 pt-2">
      <button type="button" data-radar-ref="${index}" class="text-left font-semibold text-cyan-300 hover:underline break-words">${escHtml(game.title)} ↗</button>
      <p>${escHtml(market)} · ${escHtml(change)} · ${week}</p>
      <ol class="grid grid-cols-8 gap-0.5 text-center tabular-nums" aria-label="Hạng Top 50 theo ngày">${dates.map((day, i) => {
        const style = i === 7 ? 'bg-teal-800 text-white' : i === 0 ? 'bg-indigo-950 text-indigo-200' : 'bg-slate-950/70 text-slate-300';
        const label = ranks[i] == null ? 'Thiếu hạng Top 50' : `Hạng ${ranks[i]}`;
        return `<li class="rounded py-1 ${style}" title="${escHtml(day)} · ${escHtml(label)}" aria-label="${escHtml(day)} · ${escHtml(label)}">
          <small class="block text-[10px]">${escHtml(day.slice(8) + '/' + day.slice(5,7))}</small><b>${escHtml(ranks[i] ?? '—')}</b></li>`;
      }).join('')}</ol>
      <p class="text-slate-400">${escHtml(game.basis)}</p></li>`;
  }).join('');
  return `<section data-radar-evidence class="min-w-0 space-y-2 break-words">
    <h5 class="font-semibold text-white text-sm">Biến động của cả nhóm</h5>
    <p>Game tăng hạng trên số so sánh được · So với hôm trước <b>${daily}</b> · So với 7 ngày trước <b>${weekly}</b>.</p>
    <p>${card.count}/${density.total} game (${card.share}% mẫu) · ${card.studios} studio có tên · ${card.curated} game đã duyệt. Nhóm đứng thứ ${density.position}/${density.groups} theo số game.</p>
    ${density.limits.length ? `<p class="text-amber-200">Chưa đủ dữ liệu đánh giá cạnh tranh. ${escHtml(density.limits.join('. '))}. Điểm mật độ tối đa 7/15.</p>` : ''}
    <h5 class="font-semibold text-white pt-1">Game tham khảo · Chọn tên để kiểm tra nhãn</h5>
    <p>${card.candidates} game khớp bộ lọc · ${card.observed_ranks}/${card.possible_ranks} lượt ghi nhận hạng trong 7 ngày. Ô đầu là mốc 7 ngày trước. Dấu — chỉ ngày thiếu hạng hoặc ngoài Top 50.</p>
    <ul class="space-y-3">${games}</ul></section>`;
}

function radarPlanHtml(card) {
  const plan = card.five_day_plan;
  return `<section data-radar-plan class="min-w-0 space-y-2 break-words">
    <h5 class="text-sm text-white font-semibold">Kế hoạch 5 ngày · ${escHtml(plan.title)}</h5>
    <p><b class="text-teal-200">Độ khó dự kiến · ${escHtml(plan.difficulty)}</b> · ${escHtml(plan.reason)}</p>
    <p>${escHtml(plan.constraint)} ${card.unity_template ? 'Có thể xuất project Unity từ sổ ý tưởng.' : 'Có tài liệu thiết kế, chưa có project Unity mẫu.'}</p>
    <ol class="space-y-2 pt-1">${plan.days.map(step => `<li class="flex gap-2 items-start">
      <span aria-hidden="true" class="shrink-0 rounded-md bg-teal-950 text-teal-200 font-semibold w-6 leading-6 text-center">${step.day}</span>
      <div><b class="text-slate-100"><span class="sr-only">Ngày ${step.day} · </span>${escHtml(step.title)}</b><p>${escHtml(step.task)}</p></div></li>`).join('')}</ol>
    <div class="rounded-lg bg-slate-950/60 p-3"><b class="text-teal-200">KPI · ${escHtml(card.metric)}</b><p>${escHtml(plan.measurement)}</p></div>
  </section>`;
}

function radarComparisonHtml(items) {
  const rows = items.map((item, i) => {
    const plan = item.five_day_plan;
    const estimate = item.effort == null ? 'Chưa ước tính' : `${item.effort} ngày công`;
    const summary = item.experiment.replace(plan.title + ': ', '').split('. ')[0];
    return `<tr data-radar-row="${i}">
      <th scope="row"><button type="button" data-radar-choice="${i}" aria-controls="radarSelected" aria-pressed="false">
        <span class="text-teal-200 font-bold text-sm">${i+1}. ${escHtml(plan.title)}</span> · ${escHtml(item.mechanic)}
        <span class="block text-slate-300 font-normal">${escHtml(summary)}</span></button></th>
      <td data-label="Điểm"><b class="text-white text-base">${item.priority_score ?? item.score}</b>/100${item.effort == null ? '<small>Tạm tính</small>' : ''}</td>
      <td data-label="Tăng 1 ngày">${radarGrowth(item.rising, item.compared)}</td>
      <td data-label="Tăng 7 ngày">${radarGrowth(item.week_rising, item.week_compared)}</td>
      <td data-label="Mật độ">${item.count} game<small>${item.studios} studio · ${item.share}%</small></td>
      <td data-label="Độ khó Unity">${escHtml(plan.difficulty)}<small>${estimate}</small></td>
      <td data-label="Đề xuất" class="text-amber-200">${escHtml(item.decision)}</td></tr>`;
  }).join('');
  return `<table class="radar-options"><caption class="sr-only">So sánh ý tưởng prototype Unity theo điểm ưu tiên</caption>
    <thead><tr><th>Ý tưởng · Cơ chế</th><th>Điểm</th><th>Tăng 1 ngày</th><th>Tăng 7 ngày</th><th>Mật độ trong mẫu</th><th>Độ khó Unity</th><th>Đề xuất</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
}

function setRadarDownload(date, brief, requestedFilters) {
  const button = document.getElementById('downloadRadarBrief');
  button.disabled = !brief;
  button.onclick = null;
  if (!brief) return;
  button.onclick = () => {
    if (requestedFilters !== radarFilters().toString() || date !== document.getElementById('targetDate').value) {
      loadResearchPicks();
      return;
    }
    const url = URL.createObjectURL(new Blob(['\uFEFF', brief], {type:'text/plain;charset=utf-8'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = `radar-${date}.txt`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
}

function renderRadarDetail(panel, item, scope) {
  const lead = item.references[0];
  const parts = item.score_breakdown;
  const fit = item.effort_source === 'default' ? 'Chưa ước tính · tạm dùng 12/25 điểm'
    : item.effort_source === 'lead' ? `Theo ${lead.title} · ${item.effort} ngày công`
    : `${item.effort}/${scope.plan.capacity} ngày công`;
  const criteria = [['Đà tăng', parts.momentum, 35], ['Mật độ', parts.competition, 15],
    ['Độ tin cậy', parts.evidence, 25], ['Khả thi Unity', parts.prototype_fit, 25]];
  panel.dataset.mechanic = item.mechanic;
  panel.innerHTML = `<div class="flex gap-2 items-center flex-wrap justify-between">
      <h4 class="text-base font-semibold text-white">${escHtml(item.five_day_plan.title)} · ${escHtml(item.mechanic)}</h4>
      <div class="flex flex-wrap gap-2" data-actions><button type="button" data-deepseek class="rounded-lg bg-slate-800 text-cyan-200 px-3 py-2">Mở DeepSeek cho game dẫn đầu</button></div>
    </div>
    <p class="text-sm text-slate-100">${escHtml(item.experiment)}</p>
    <p><b class="text-amber-200">${escHtml(item.decision)}</b> · ${escHtml(item.next_step)}</p>
    ${prototypePerformance.teamSummary(item)}
    <dl class="grid grid-cols-2 sm:grid-cols-4 gap-2">${criteria.map(([label, value, max]) =>
      `<div class="rounded-lg bg-slate-950/60 px-3 py-2"><dt class="text-slate-400">${label}</dt><dd class="text-base font-bold text-white tabular-nums">${value}<span class="text-xs text-slate-400">/${max}</span></dd></div>`).join('')}</dl>
    <p><b>Phạm vi Unity theo ngân sách đội</b> · ${escHtml(item.loop)}. ${escHtml(item.scope)}</p>
    <form class="flex flex-wrap items-center gap-2">
      <label>Ước tính riêng cho ${escHtml(item.mechanic)} (ngày công)
        <input type="number" min="1" max="3650" placeholder="–" value="${item.effort_source === 'mechanic' ? item.effort : ''}" class="w-20 rounded-lg bg-slate-800 p-2 text-white">
      </label>
      <button class="rounded-lg bg-teal-800 px-3 py-2 text-white">Lưu</button>
      <span class="text-slate-400">${escHtml(fit)}</span>
    </form>
    <div class="grid grid-cols-1 lg:grid-cols-2 gap-5 border-t border-slate-700 pt-3">${radarPlanHtml(item)}${radarEvidenceHtml(item)}</div>
    <button type="button" data-back class="text-teal-200 hover:underline">↑ Quay lại bảng so sánh</button>`;
  bindEffortForm(panel.querySelector('form'), prototypePlan.mechanic_estimates, item.mechanic);
  panel.querySelector('[data-actions]').prepend(prototypeIdeas.saveButton(item, scope));
  for (const button of panel.querySelectorAll('[data-radar-ref]')) {
    const game = item.references[button.dataset.radarRef];
    button.onclick = () => openGameModal(game.game_id, {...game, target_date:scope.target_date}, false, true);
  }
  panel.querySelector('[data-deepseek]').onclick = async () => {
    await openGameModal(lead.game_id, {...lead, target_date:scope.target_date});
    if (currentActiveModalGame?.game_id !== lead.game_id) return;
    const topic = document.getElementById('deepseekTopic');
    topic.value = 'unity_opportunity';
    topic.scrollIntoView({block:'center'});
    topic.focus({preventScroll:true});
  };
}

function renderOpportunities(data, focusMechanic, scope) {
  const list = document.getElementById('opportunityList');
  const status = document.getElementById('opportunityStatus');
  const previous = list.querySelector('#radarSelected');
  const selected = focusMechanic || previous?.dataset.mechanic;
  const drafts = new Map();
  if (previous) drafts.set(previous.dataset.mechanic, previous.querySelector('input').value);
  list.replaceChildren();
  list.inert = false;
  if (!data.items.length) {
    const reason = !data.total ? 'Chưa có bảng xếp hạng dùng được cho ngày và thị trường đã chọn.'
      : data.missing_previous ? `Thiếu bảng ngày ${data.missing_previous} cùng nguồn và phạm vi để đo biến động.`
      : data.curated_only && !data.curated ? `Chưa có game nào được duyệt nhãn trong ${data.total} game. Bỏ bộ lọc nhãn để xem các gợi ý cần xác minh.`
      : 'Chưa có cơ chế đủ tín hiệu. Hãy đổi ngày, thị trường hoặc bộ lọc.';
    status.textContent = `${data.date} · ${reason}`;
    return;
  }
  status.textContent = `${data.date} · ${data.items.length}/${data.eligible} nhóm · ${data.labeled}/${data.total} game Top 50 có nhãn dùng được, ${data.curated} đã duyệt. ${data.curated_only ? 'Chỉ dùng nhãn đã duyệt.' : 'Có thể gồm nhãn suy đoán.'}`;
  list.innerHTML = `<p>Chọn ý tưởng để xem chi tiết. Cột tăng hạng ghi số game tăng trên số game so sánh được. Mật độ chỉ phản ánh mẫu Top 50 và có thể thấp do thiếu nhãn.</p>
    ${radarComparisonHtml(data.items)}
    <article id="radarSelected" aria-label="Chi tiết ý tưởng" tabindex="-1" class="rounded-xl bg-slate-900 p-3 sm:p-4 space-y-3 break-words"></article>`;
  const panel = list.querySelector('#radarSelected');
  const rows = list.querySelectorAll('[data-radar-row]');
  function choose(index, navigate) {
    if (panel.dataset.mechanic) drafts.set(panel.dataset.mechanic, panel.querySelector('input').value);
    const item = data.items[index];
    rows.forEach((row, i) => {
      row.classList.toggle('is-selected', index === i);
      row.querySelector('button').setAttribute('aria-pressed', String(index === i));
    });
    renderRadarDetail(panel, item, scope);
    if (drafts.has(item.mechanic)) panel.querySelector('input').value = drafts.get(item.mechanic);
    panel.querySelector('[data-back]').onclick = () => {
      rows[index].querySelector('button').focus({preventScroll:true});
      list.scrollIntoView({block:'start'});
    };
    if (navigate) {
      panel.focus({preventScroll:true});
      panel.scrollIntoView({block:'start'});
    }
  }
  rows.forEach((row, i) => { row.onclick = () => choose(i, true); });
  const index = data.items.findIndex(item => item.mechanic === selected);
  if (focusMechanic && index < 0) showToast('Nhóm đã rời Top 5. Chọn cơ chế trong bộ lọc để xem lại.');
  choose(Math.max(0, index), !!focusMechanic && index >= 0);
}

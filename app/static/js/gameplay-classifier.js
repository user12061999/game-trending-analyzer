function setupGameplayClassifier(game, requestId, review, dna, cached) {
  const get = id => document.getElementById(id);
  const input = get('classifierText');
  const status = get('classifierStatus');
  const results = get('classifierResults');
  const fetchButton = get('fetchGameDescription');
  const classify = get('classifyGame');
  const local = get('classifyLocal');
  const manual = get('manualMechanic');
  const chartButton = get('reviewChartLabels');
  const storeButton = get('reviewStoreLabels');
  const classifier = get('gameplayClassifier');
  const chartField = dna?.origin === 'title' ? 'tên game' : 'thể loại';
  chartButton.hidden = !dna?.evidence?.length;
  chartButton.textContent = 'Duyệt gợi ý từ ' + chartField;
  storeButton.hidden = !cached?.description;
  storeButton.textContent = cached ? 'Xem mô tả đã quét ngày ' + new Date(cached.scanned_at).toLocaleDateString('vi-VN') : '';
  manual.value = '';
  const gid = encodeURIComponent(game.game_id);
  const active = () => requestId === modalRequestId;
  let source = '';
  classifier.open = false;
  input.value = (game.description || '').slice(0, 6000);
  status.textContent = '';
  results.replaceChildren();
  function busy(flag) {
    input.disabled = fetchButton.disabled = classify.disabled = local.disabled = flag;
    manual.disabled = get('manualSuggest').disabled = flag;
    chartButton.disabled = storeButton.disabled = flag;
    results.querySelectorAll('button,input').forEach(el => el.disabled = flag);
  }
  busy(false);
  input.oninput = () => {
    results.replaceChildren();
    status.textContent = '';
    source = '';
  };
  get('inspectGameShots').onclick = () => {
    if (currentModalScreenshots.length) openScreenshotLightbox(0);
    else status.textContent = 'Chưa có ảnh. Hãy đợi tải xong hoặc kiểm tra trang cửa hàng.';
  };
  fetchButton.onclick = async () => {
    if (input.value.trim() && !confirm('Thay nội dung đang nhập bằng mô tả cửa hàng hiện tại?')) return;
    busy(true);
    status.textContent = 'Đang tải mô tả…';
    try {
      const params = new URLSearchParams({platform: game.platform, country: game.country});
      const data = await intelApi(`/store-description/${gid}?${params}`);
      if (!active()) return;
      input.value = data.description;
      source = data.source_url || '';
      results.replaceChildren();
      status.textContent = 'Đã tải mô tả hiện tại. Kiểm tra nội dung trước khi gửi.';
    } catch (error) { if (active()) status.textContent = error.message; }
    finally { if (active()) busy(false); }
  };
  classify.onclick = () => suggest('deepseek');
  local.onclick = () => suggest('local');
  chartButton.onclick = () => {
    classifier.open = true;
    suggest('chart');
  };
  storeButton.onclick = () => {
    if (input.value.trim() && input.value !== cached.description && !confirm('Thay nội dung đang nhập bằng mô tả đã quét?')) return;
    classifier.open = true;
    suggest('batch');
  };
  get('manualSuggest').onclick = () => suggest('manual');
  manual.onchange = () => { results.replaceChildren(); status.textContent = ''; };
  async function suggest(mode) {
    if (mode === 'manual' && !manual.value) {
      status.textContent = 'Chọn cơ chế bạn đã quan sát được.';
      return;
    }
    if (!['batch', 'chart'].includes(mode) && input.value.trim().length < 20) {
      status.textContent = 'Nhập ít nhất 20 ký tự hoặc tải mô tả cửa hàng.';
      return;
    }
    results.replaceChildren();
    busy(true);
    status.textContent = 'Đang đối chiếu nhãn với nội dung…';
    try {
      let data;
      if (mode === 'chart') {
        data = {model: 'Từ ' + chartField + ' · ' + game.snapshot_date + ' · ' + game.country.toUpperCase(),
          suggestions: dna.evidence.map(item => ({...item, dimension: 'mechanics'}))};
      } else if (mode === 'batch') {
        data = cached;
      } else if (mode === 'manual') {
        data = {model: 'Thủ công', suggestions: [{dimension: 'mechanics', label: manual.value, quote: input.value.trim().slice(0, 240)}]};
      } else {
        data = await intelApi('/classify-gameplay', intelJson('POST', {text: input.value, mode}));
      }
      if (!active()) return;
      if (mode === 'batch') {
        input.value = data.description;
        source = data.source_url || '';
      }
      if (!data.suggestions.length) {
        status.textContent = 'Không có nhãn kèm trích dẫn phù hợp. Hãy bổ sung mô tả cụ thể hơn.';
        return;
      }
      status.textContent = `${data.model} · Kiểm tra trích dẫn và chọn nhãn muốn thêm. Chưa lưu.`;
      const options = data.suggestions.map(item => {
        const row = document.createElement('label');
        row.className = 'block cursor-pointer rounded-lg bg-slate-900 p-2';
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.checked = mode === 'manual';
        const evidence = item.confidence ? ` · Tin cậy ${item.confidence.toLowerCase()} (${item.reason})` : '';
        row.append(box, ` ${item.label}${evidence} · “${item.quote}”`);
        results.append(row);
        return {box, item};
      });
      const save = document.createElement('button');
      save.className = 'rounded-lg bg-teal-800 p-2 text-white';
      save.textContent = 'Duyệt và thêm nhãn đã chọn';
      results.append(save);
      save.onclick = async () => {
        const chosen = options.filter(o => o.box.checked);
        if (!chosen.length) { status.textContent = 'Chọn ít nhất một nhãn để lưu.'; return; }
        busy(true);
        try {
          const path = `/segments/${gid}`;
          const old = await intelApi(path);
          if (!active()) return;
          const evidenceUrl = mode === 'chart' ? (game.source_url || game.store_url || '') : source;
          const update = {mechanics: old.mechanics, monetization: old.monetization,
            notes: old.notes || '', source_url: old.source_url || (/^https?:\/\//i.test(evidenceUrl) ? evidenceUrl : '')};
          for (const {item} of chosen) {
            const tags = update[item.dimension];
            if (tags.includes(item.label)) continue;
            tags.push(item.label);
            const note = `Đã duyệt (${data.model}) · ${item.label}: ${item.quote}`;
            if (update.notes.length + note.length < 2000) update.notes = `${update.notes}\n${note}`.trim();
          }
          await intelApi(path, intelJson('PUT', update));
          loadDesignRadar();
          loadResearchPicks();
          if (!active()) return;
          results.replaceChildren();
          status.textContent = 'Đã lưu nhãn và cập nhật thống kê.';
          const response = await fetch(`/api/game/${gid}?${chartParams(game)}`);
          const details = await response.json();
          if (active() && details.dna) {
            chartButton.hidden = !details.dna.evidence?.length;
            renderGameDNA(details.dna);
          }
        } catch (error) { if (active()) status.textContent = error.message; }
        finally { if (active()) busy(false); }
      };
    } catch (error) { if (active()) status.textContent = error.message; }
    finally { if (active()) busy(false); }
  }
  if (review?.scanned_at) {
    if (cached?.description) suggest('batch');
    else status.textContent = 'Kết quả quét đã hết hạn. Bạn có thể tải lại mô tả cửa hàng.';
  }
}

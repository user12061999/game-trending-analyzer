const prototypeUnity = (function createPrototypeUnity() {
  async function download(button, idea, data, message) {
    button.disabled = true;
    message.textContent = 'Đang đóng gói project…';
    const params = new URLSearchParams({version:data.idea_version, revision:data.revision});
    if (data.plan_version) params.set('plan_version', data.plan_version);
    try {
      const response = await fetch(`/api/intelligence/ideas/${idea.id}/unity?${params}`, {cache:'no-store'});
      if (!response.ok) throw new Error((await response.json()).detail || 'Chưa xuất được project.');
      const blob = await response.blob();
      if (!button.isConnected) return;
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = response.headers.get('Content-Disposition')?.match(/filename="([\w-]+\.zip)"/)?.[1] || 'Radar-Prototype.zip';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      message.textContent = 'Giải nén vào thư mục mới, mở bằng Unity 2022.3.62f3 rồi bấm Play. Nếu cần, chọn Tools → Radar → Open Prototype.';
    } catch (err) { message.textContent = err.message; }
    finally { button.disabled = false; }
  }

  function attach(host, idea, data, onSaved) {
    const spec = data.unity;
    if (!spec) {
      host.textContent = 'Hiện có thể xuất project Unity cho Merge, Sort và Block Puzzle.';
      return;
    }
    const active = idea.rounds.at(-1)?.plan_version === data.plan_version && ['prototype','playtest'].includes(idea.stage);
    const canImport = active && spec.matchesMetric;
    const hint = !data.plan_version ? 'Bản nháp chỉ dùng để chơi thử. Chọn prototype rồi xuất lại để nhập KPI.'
      : !active ? 'Đây là vòng đã đóng hoặc vòng cũ. Có thể tải lại để tham khảo.'
      : !spec.matchesMetric ? 'KPI đã tùy chỉnh. Đối chiếu với CSV và ghi kết quả thủ công.' : '';
    host.innerHTML = `<div class="flex flex-wrap items-center justify-between gap-2">
        <b class="text-teal-200">Unity 2022.3 · ${spec.levels} màn · ${spec.variants.length === 2 ? 'A/B' : 'Bản A'}</b>
        <button type="button" data-zip class="rounded-lg bg-indigo-700 hover:bg-indigo-600 px-3 py-2 text-white disabled:opacity-50">Tải project Unity .zip</button></div>
      <p>Mẫu ${escHtml(spec.mechanic)} đo “${escHtml(spec.metric)}”. ZIP kèm GDD, chi phí và ghi chú đã lưu. Luật chơi theo mẫu, cần tự chỉnh mã nếu thay đổi giả thuyết.</p>
      <p role="status" data-zip-status class="text-amber-200"></p>
      ${canImport ? `<details class="space-y-2" data-csv><summary class="text-indigo-200 cursor-pointer font-semibold">Nhập kết quả Unity từ CSV</summary>
        <label class="block">Chọn tệp runs-…csv trong thư mục Playtests sau khi dừng Play. Xem trung bình ván hoàn thành mới theo phiên bản và màn.
          <input type="file" accept=".csv,text/csv" class="block max-w-full mt-2"></label>
        <p role="status" class="whitespace-pre-line text-amber-200"></p>
        <button type="button" hidden class="rounded-lg bg-teal-700 px-3 py-2 text-white disabled:opacity-50">Lưu kết quả vào sổ</button>
      </details>` : `<p class="text-amber-200">${hint}</p>`}`;
    const zip = host.querySelector('[data-zip]');
    zip.onclick = () => download(zip, idea, data, host.querySelector('[data-zip-status]'));
    if (!canImport) return;
    const panel = host.querySelector('[data-csv]');
    const input = panel.querySelector('input'), save = panel.querySelector('button'), message = panel.querySelector('p');
    const path = `/ideas/${idea.id}/unity/results`;
    let payload;
    input.onchange = async () => {
      payload = null;
      save.hidden = true;
      const file = input.files[0];
      if (!file) { message.textContent = ''; return; }
      if (file.size > 1000000 || !file.size) { message.textContent = 'Chọn tệp CSV có dữ liệu, tối đa 1 MB.'; return; }
      input.disabled = true;
      message.textContent = 'Đang kiểm tra dữ liệu…';
      try {
        payload = {version:idea.version, plan_version:data.plan_version, content:await file.text()};
        const result = await intelApi(path, intelJson('POST', payload));
        const lines = result.items.map(row => `${row.variant} · ${row.runs} ván · Trung bình ${row.value.toLocaleString('vi-VN', {maximumFractionDigits:6})} · ${row.met ? 'Đạt' : 'Chưa đạt'}`);
        if (!lines.length) lines.push('Chưa có ván hoàn thành mới.');
        lines.push(`${result.aborted} ván bỏ dở · ${result.skipped} ván đã lưu`);
        message.textContent = lines.join('\n');
        save.hidden = !result.items.length;
      } catch (err) { message.textContent = err.message; }
      finally { input.disabled = false; }
    };
    save.onclick = async () => {
      if (!payload || save.hidden || save.disabled) return;
      input.disabled = save.disabled = true;
      try {
        const updated = await intelApi(path, intelJson('POST', {...payload, save:true}));
        onSaved(updated);
      } catch (err) { message.textContent = err.message; }
      finally { input.disabled = save.disabled = false; }
    };
  }
  return {attach};
})();

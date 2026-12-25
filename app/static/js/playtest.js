// The exported page contains only this engine and numeric parameters, never store data.
function runPlaytest(mode, seed, embedded) {
  const board = document.querySelector('main');
  const info = document.querySelector('output');
  const goal = document.querySelector('p');
  const progress = document.querySelector('progress');
  const pick = n => Math.floor((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296 * n);
  const cells = [];
  const initial = seed;
  const puzzle = mode === 'prism', garden = mode === 'garden';
  const size = puzzle ? 16 : garden ? 6 : 9;
  board.style.gridTemplateColumns = `repeat(${puzzle ? 4 : 3},1fr)`;
  const shapes = ['◆','✦','●','▲'];
  const colors = ['#58edcd','#ffbc67','#b693ff','#ff78a9'];
  const target = puzzle ? 8 : garden ? 65 : 14;
  const limit = puzzle ? 24 : garden ? 42 : 20;
  const settings = puzzle ? [650, 950] : garden ? [12, 10] : [65, 45];
  const parameter = puzzle ? 'reveal_ms' : garden ? 'flowers_per_level' : 'speedup_ms';
  const variant = document.querySelector('select');
  const summary = document.querySelector('section');
  const save = document.querySelector('#csv');
  const runs = [];
  const status = document.querySelector('#storage');
  const recent = document.querySelector('details div');
  function showHistory(detail = '') {
    save.disabled = !runs.length;
    const last = runs.at(-1);
    const headline = detail ? `Ván ${runs.length} · ${last.variant} · ${detail}` : `Lịch sử A/B · ${runs.length} ván`;
    summary.textContent = [headline, ...['A','B'].map(key => {
      const sample = runs.filter(r => r.variant === key);
      if (!sample.length) return `${key} · Chưa có ván`;
      const mean = field => (sample.reduce((sum,r) => sum+r[field],0)/sample.length).toFixed(1);
      return `${key} · Thắng ${sample.filter(r => r.won).length}/${sample.length} · TB ${mean('score')} điểm, ${mean('turns')} lượt`;
    })].join('\n');
    recent.textContent = runs.slice(-10).reverse().map(r =>
      `${new Date(r.finished_at).toLocaleString('vi-VN')} · ${r.variant} · ${r.won ? 'Thắng' : 'Thua'} · ${r.score}/${r.target} · ${r.turns} lượt · ${(r.elapsed_ms/1000).toFixed(1)} s`
    ).join('\n') || 'Chưa có ván kết thúc.';
  }
  if (embedded) {
    window.addEventListener('message', event => {
      const data = event.data;
      if (event.source !== parent || data?.mode !== mode || data.seed !== initial || data.type !== 'playtest-history') return;
      status.textContent = data.saved ? 'Trình duyệt lưu 200 ván gần nhất cho từng game và mẫu.' :
        'Không lưu được lịch sử. Hãy tải CSV trước khi rời mẫu.';
      if (data.runs && !runs.length) {
        runs.push(...data.runs);
        showHistory();
      }
    });
    parent.postMessage({type:'playtest-ready', mode, seed:initial}, '*');
  }
  let setting, started, milestone, outcomes;
  for (const [i, value] of settings.entries()) {
    const label = puzzle ? `Hiện cặp sai ${value} ms` : garden ? `Nâng cấp mỗi ${value} hoa` : `Nhanh thêm ${value} ms/sao`;
    variant.add(new Option(`${i ? 'B' : 'A'} · ${label}`, i ? 'B' : 'A'));
  }
  function record() {
    const errors = actions => actions.filter(action => action === 'penalty').length;
    const run = {mode, seed:initial, variant:variant.value, [parameter]:setting, score, target,
      won:Number(score >= target), turns:outcomes.length, elapsed_ms:Math.round(performance.now()-started)};
    if (puzzle) run.misses_before_first_pair = milestone === null ? outcomes.length : milestone - 1;
    else if (garden) run.first_upgrade_turn = milestone;
    else Object.assign(run, {penalties_first5:errors(outcomes.slice(0,5)), penalties_last5:errors(outcomes.slice(-5)),
      timeouts:outcomes.filter(action => action === 'timeout').length});
    run.finished_at = new Date().toISOString();
    runs.push(run);
    if (embedded) {
      if (runs.length > 200) runs.shift();
      parent.postMessage({type:'playtest-run', mode, seed:initial, run}, '*');
    }
    const detail = puzzle ? `${run.misses_before_first_pair} lần sai trước cặp đầu` : garden ?
      (milestone === null ? 'Chưa nâng cấp' : `Nâng cấp lần đầu ở lượt ${milestone}`) :
      `Chạm × đầu/cuối: ${run.penalties_first5}/5 và ${run.penalties_last5}/5 · Lỡ ${run.timeouts} nhịp`;
    showHistory(detail);
  }
  save.onclick = () => {
    const csv = [Object.keys(runs[0]), ...runs.map(Object.values)].map(row => row.join(',')).join('\r\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}));
    a.download = `playtest-${mode}-${initial}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  let values, first, score, turns, power, timer, active, done;
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const effects = document.querySelector('#effects');
  const result = document.querySelector('#result');
  const beat = document.querySelector('#beat');
  const spring = 'cubic-bezier(.18,.85,.3,1.35)';
  let streak = 0;
  function move(el, transforms, duration, delay = 0, easing = spring) {
    if (motion.matches) return;
    for (const a of el.getAnimations()) if (a.id === 'gesture') a.cancel();
    el.animate({transform:transforms}, {id:'gesture', duration, delay, easing, fill:'backwards'});
  }
  function burst(cell, label, color, finale = false) {
    if (motion.matches) return;
    const origin = document.createElement('div');
    origin.style.left = cell ? `${cell.offsetLeft + cell.offsetWidth/2}px` : '50%';
    origin.style.top = cell ? `${cell.offsetTop + cell.offsetHeight/2}px` : '50%';
    origin.style.color = color;
    effects.append(origin);
    if (effects.childElementCount > 4) effects.firstChild.remove();
    const duration = finale ? 1100 : 570;
    const count = finale ? 30 : 8;
    for (let n=0; n<count; n++) {
      const spark = document.createElement('i');
      spark.style.background = finale ? colors[n%4] : n%3 ? color : '#fff';
      origin.append(spark);
      const angle = n * 2*Math.PI/count;
      const radius = (finale ? 146 : 43) * (.78 + (n%5)*.09);
      const x = Math.cos(angle)*radius, y = Math.sin(angle)*radius;
      spark.animate([
        {transform:'scale(.4)',opacity:0},
        {transform:`translate(${x*.78}px,${y*.78-14}px) rotate(145deg)`,opacity:1,offset:.34},
        {transform:`translate(${x}px,${y+(finale?85:18)}px) rotate(320deg) scale(.3)`,opacity:0}
      ],{duration,delay:finale?140:0,fill:'both',easing:'ease-out'});
    }
    if (label) {
      const text = document.createElement('b');
      text.textContent = label;
      origin.append(text);
      text.animate([{transform:'scale(.6)'},{transform:'translateY(-21px) scale(1.12)',offset:.32,opacity:1},
        {transform:'translateY(-50px)',opacity:0}],{duration:690,fill:'forwards'});
    }
    origin.animate({opacity:[1,1]}, duration+160).onfinish = () => origin.remove();
  }
  function feedback(i, delta, upgrade = false) {
    streak = delta > 0 ? streak+1 : 0;
    if (delta > 0) {
      const label = upgrade ? `✿ +${delta} ↑` : !garden && streak >= 3 ? `Chuỗi ${streak}` : `+${delta}`;
      burst(cells[i], label, garden ? '#ffc0e4' : '#80ffde');
      move(info,['scale(1)','scale(1.09)','scale(1)'],270);
    } else {
      burst(cells[i], delta < 0 ? '−1' : '×', '#ff819c');
      move(board,['none','translateX(-4px)','translateX(4px)','translateX(-2px)','none'],210,0,'ease-out');
    }
  }
  function finishScene() {
    const won = score >= target;
    result.hidden = false;
    result.classList.toggle('won',won);
    result.querySelector('strong').textContent = won ? (puzzle ? 'Ghép trọn bộ!' : garden ? 'Vườn bội thu!' : 'Chạm tới các vì sao!') : 'Hết lượt';
    result.querySelector('span').textContent = won ? `${score}/${target} · ${limit-turns} lượt` : `Còn thiếu ${target-score} ${puzzle?'cặp':garden?'hoa':'sao'}`;
    move(result,['scale(0)','scale(1.06)','scale(1)'],420,puzzle ? 460 : 180,'ease-out');
    if (won) burst(null,'','#fff',true);
    move(document.querySelector('footer button'),['none','scale(1.1)','none'],360,550);
  }
  function paint() {
    cells.forEach((button, i) => {
      const v = values[i];
      const show = puzzle ? first === i || v < 0 : garden || v !== 0;
      button.style.color = !show ? '#9baacd' : garden ? ['#abddeb','#9af3ce','#5de298','#ff9bd1'][v] :
        puzzle ? colors[Math.max(0,v)%4] : v === 1 ? '#ffda73' : '#ff7796';
      button.classList.toggle('matched',puzzle && v < 0);
      button.classList.toggle('reward',garden ? v === 3 : !puzzle && v === 1);
      button.classList.toggle('lit', show);
      const face = puzzle ? (v < 0 ? '✓' : show ? shapes[v%4] + (v < 4 ? 'Ⅰ' : 'Ⅱ') : '◇') :
        garden ? (v >= 3 ? '✿ +'+power : ['◌','🌱','🌿'][v]) : ['·','✦','×'][v];
      if (button.firstChild.textContent !== face) button.firstChild.textContent = face;
      button.disabled = done || (puzzle && (first === i || v < 0));
    });
    progress.max = target;
    progress.value = score;
    const unit = puzzle ? 'cặp' : garden ? 'hoa' : 'sao';
    info.textContent = `${score}/${target} ${unit}  ·  ` + (done ? (score >= target ? 'Hoàn thành!' : 'Hết lượt, thử lại nhé!') :
      `${turns} lượt còn lại${garden ? '  ·  Thu hoạch +'+power : ''}`);
  }
  function spawn() {
    values.fill(0);
    const star = pick(size);
    values[star] = 1;
    values[(star+1+pick(size-1))%size] = 2;
    paint();
    move(cells[star].firstChild,['scale(.65) rotate(-35deg)','scale(1)'],175);
    const duration = Math.max(720, 1700-score*setting);
    beat.getAnimations().forEach(a => a.cancel());
    if (!motion.matches) beat.animate({transform:['scaleX(1)','scaleX(0)']},{duration,fill:'forwards'});
    timer = setTimeout(() => { feedback(star,0); finishTurn('timeout'); }, duration);
  }
  function finishTurn(action) {
    clearTimeout(timer);
    outcomes.push(action);
    if (milestone === null && (puzzle ? score > 0 : garden && power > 2)) milestone = outcomes.length;
    turns--;
    done = turns <= 0 || score >= target;
    if (done) record();
    if (!done && !garden && !puzzle) spawn();
    else paint();
    if (done) {
      beat.getAnimations().forEach(a => a.cancel());
      finishScene();
    }
  }
  function play(i) {
    if (done || !active) return;
    if (!puzzle && !garden && !values[i]) return;
    started ??= performance.now();
    if (puzzle) {
      move(cells[i],['perspective(300px) rotateY(78deg)','perspective(300px) rotateY(0deg)'],210);
      if (first === null) { first = i; paint(); return; }
      if (values[first] === values[i]) {
        for (const j of [first,i]) {
          cells[j].dataset.pair = cells[first].textContent;
          cells[j].style.setProperty('--pair',cells[first].style.color);
        }
        burst(cells[first],'',cells[first].style.color);
        feedback(i,1);
        for (const j of [first,i]) move(cells[j],['scale(.92)','scale(1.1)','scale(.9)'],440,0,'ease-out');
        values[first] = values[i] = -1;
        score++;
      } else {
        cells[i].firstChild.textContent = shapes[values[i]%4] + (values[i]<4 ? 'Ⅰ' : 'Ⅱ');
        cells[i].classList.add('lit');
        cells[i].style.color = colors[values[i]%4];
        active = false;
        timer = setTimeout(() => {
          feedback(i,0);
          for (const j of [first,i]) move(cells[j],['rotateY(-78deg)','rotateY(0)'],190);
          first = null; active = true; finishTurn('miss');
        }, setting);
        return;
      }
      first = null;
    } else if (garden) {
      const ripe = values[i] === 3;
      if (ripe) {
        const gain = power;
        score += gain; values[i] = 0; power = 2 + Math.floor(score/setting);
        feedback(i,gain,power > gain);
      } else burst(cells[i],'','#76ddff');
      for (const j of [i, (i+1)%size, (i+size-1)%size]) {
        move(cells[j].firstChild,['scale(.65) rotate(-12deg)','scale(1.12) rotate(6deg)','scale(1)'],360,j===i?0:85,'ease-out');
        if (j !== i || !ripe) values[j] = Math.min(3, values[j]+1);
      }
    } else {
      feedback(i,values[i] === 1 ? 1 : score ? -1 : 0);
      score = Math.max(0, score + (values[i] === 1 ? 1 : -1));
    }
    finishTurn(!puzzle && !garden && values[i] === 2 ? 'penalty' : 'play');
  }
  function reset() {
    clearTimeout(timer);
    document.getAnimations().filter(a => a.id === 'gesture' || a.effect.target === beat).forEach(a => a.cancel());
    effects.replaceChildren();
    result.hidden = true;
    streak = 0;
    seed = initial; first = null; score = 0; power = 2; done = false; active = true;
    turns = limit;
    setting = settings[variant.selectedIndex];
    started = milestone = null;
    outcomes = [];
    values = Array.from({length:size}, (_, i) => puzzle ? i%8 : garden ? pick(4) : 0);
    for (let i=size-1; i>0; i--) {
      const j = pick(i+1);
      [values[i], values[j]] = [values[j], values[i]];
    }
    goal.textContent = puzzle ? 'Lật hai ô cùng hình và số. Ghép hết 8 cặp trong 24 lượt.' : garden ?
      `Chạm để tưới ô và hai ô liền kề. Thu hoa ✿ để tăng năng suất sau mỗi ${setting} hoa.` :
      'Chạm ✦ đầu tiên để bắt đầu. Thu 14 sao trong 20 nhịp. Chạm × mất một sao.';
    if (!garden && !puzzle) values[pick(size)] = 1;
    paint();
    cells.forEach((cell,i) => move(cell,['translateY(9px) scale(.86)','none'],280,i*16));
  }
  for (let i=0; i<size; i++) {
    const cell = document.createElement('button');
    cell.append(document.createElement('span'));
    cell.onclick = () => play(i);
    board.append(cell);
    cells.push(cell);
  }
  document.querySelector('footer button').onclick = reset;
  variant.onchange = reset;
  reset();
}

const playtestModes = {
  prism: ['Lăng kính • Trí nhớ', 'Lật → ghi nhớ → ghép cặp', 'Sai cặp vẫn nhìn được ô thứ hai trong 650 ms. Thử tăng thời gian này nếu người chơi liên tục chọn sai cùng một ô.', 'Đo số lượt sai trước cặp đầu và tỷ lệ hoàn thành trong 24 lượt.'],
  garden: ['Vườn mây • Quản lý', 'Tưới → thu hoạch → tăng năng suất', 'Chọn giữa thu ngay và tưới nhiều ô cùng lúc. Mỗi 12 hoa tăng sản lượng một bậc để tạo mục tiêu ngắn hạn.', 'Đo số lượt tới lần nâng cấp đầu. So sánh mốc 10 và 12 hoa.'],
  orbit: ['Quỹ đạo • Phản xạ', 'Tìm sao → chạm → tránh ô phạt', 'Nhịp nhanh dần theo điểm. Chạm sai mất một sao và nhịp chậm lại, giúp người chơi phục hồi.', 'Đo tỷ lệ bấm nhầm ở 5 nhịp đầu và 5 nhịp cuối. Thử đổi tốc độ tăng độ khó.']
};

function playtestPage(mode, seed, embedded = false) {
  return `<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${playtestModes[mode][0]}</title>
  <style>*{box-sizing:border-box}body{margin:0;padding:16px;background:radial-gradient(ellipse at top,#263465,#0a1024 70%);color:#f4f7ff;text-align:center;font:14px system-ui;min-height:100vh}h2{margin:0;font-size:18px}p{color:#c4d5fe;min-height:40px;margin:8px auto;max-width:370px}main{display:grid;gap:7px;max-width:300px;margin:14px auto}button{background:#233458;color:#dae6ff;border:1px solid #50658a;border-radius:13px;padding:9px 16px;cursor:pointer;touch-action:manipulation;font-weight:bold}main button{padding:0;aspect-ratio:1;font-size:clamp(18px,6vw,28px);box-shadow:0 3px #11192d;transition:transform .12s,background .15s}button:active{transform:scale(.93)}button:focus-visible{outline:2px solid white}.lit{background:#354575;border-color:currentColor}progress{accent-color:#53edcf;width:min(300px,100%);height:9px;display:block;margin:8px auto}output{color:#83ffe5;font-weight:600}</style>
  <style>select{margin-top:8px;background:#18264a;color:white;border:1px solid #7284ab;border-radius:8px;padding:7px}section{white-space:pre-line;margin:10px auto;color:#83ffe5;line-height:1.6}small{display:block;color:#c4d5fe;max-width:360px;margin:8px auto}footer button:disabled{opacity:.5;cursor:default}</style>
  <style>
  body{--accent:#ae97ff;--sky:#392c70;overflow-x:hidden;background:radial-gradient(ellipse at 50% 32%,var(--sky),#0a1024 73%)}
  .garden{--accent:#89efc7;--sky:#154c50}.orbit{--accent:#86cbff;--sky:#173b75}
  output{display:inline-block;font-size:13px}progress{appearance:none;border:0;background:#090e24;border-radius:12px;overflow:hidden}
  progress::-webkit-progress-bar{background:transparent}progress::-webkit-progress-value{background:linear-gradient(90deg,var(--accent),#6effd6);transition:width .24s ease-out;border-radius:inherit}
  article{position:relative;max-width:300px;margin:14px auto 18px}main{margin:0;position:relative;gap:9px}
  main button{position:relative;min-width:0;background:linear-gradient(155deg,#ffffff21,#ffffff05),#192346;border-color:#a9bffe55;box-shadow:inset 0 1px #ffffff30,0 4px #0b122d,0 7px 15px #05092352;transition:transform .09s,border-color .18s}
  main button:enabled:active{transform:translateY(3px) scale(.94)}main span{display:block;white-space:nowrap}
  main .lit{background:radial-gradient(circle at 50% 60%,color-mix(in srgb,currentColor 20%,transparent),transparent 76%),#172042;border-color:currentColor;text-shadow:0 0 14px currentColor}
  .prism main button:not(.lit){background:linear-gradient(135deg,#8061d5,#423996 54%,#332876);border-color:#bdaaff85}
  .prism main button:not(.lit) span{color:#d1c2ff;font-size:1.25em;text-shadow:0 0 12px #ffdfff}
  .prism main .matched{opacity:.48;transform:scale(.9);animation:settle .54s ease-out}
  .matched:after{content:attr(data-pair);position:absolute;inset:0;display:grid;place-items:center;background:#202345;color:var(--pair);border-radius:inherit;opacity:0;animation:pair .54s ease-out}
  @keyframes pair{0%,66%{opacity:1}100%{opacity:0;transform:scale(.7)}}@keyframes settle{0%,70%{opacity:1}}
  .garden main button{border-radius:28% 28% 38% 38%;font-size:clamp(25px,9vw,36px)}
  .garden main .reward{font-size:clamp(17px,6vw,24px);background:radial-gradient(ellipse at 50% 80%,#904a74,#261e43 80%)}
  .garden main .lit:not(.reward){background:radial-gradient(ellipse at 50% 85%,#226557,#122f3c 80%)}
  .garden main span{transform-origin:center bottom}.orbit main button{border-radius:50%;font-size:clamp(28px,10vw,44px)}
  .reward span{animation:float 1.65s ease-in-out infinite}.orbit .reward:before{content:'';position:absolute;inset:6px;border:1px dashed currentColor;border-radius:50%;opacity:.65;animation:spin 8s linear infinite}
  @keyframes float{50%{transform:translateY(-3px) scale(1.08)}}@keyframes spin{to{transform:rotate(360deg)}}
  #beat{position:absolute;top:-8px;height:3px;background:#ffcf70;box-shadow:0 0 8px #ffaf59;width:100%;transform:scaleX(0);transform-origin:left}
  #effects{position:absolute;inset:0;pointer-events:none}#effects div,#effects i,#effects b{position:absolute}#effects i{width:5px;height:9px;border-radius:3px;left:-2px;top:-4px}
  #effects b{left:-42px;top:-14px;width:84px;font-size:18px;font-weight:900;text-shadow:0 2px 3px #060a22,0 0 6px #000}
  #result{position:absolute;inset:0;margin:auto;width:90%;height:fit-content;padding:18px 6px;border:1px solid #b3bcee;border-radius:22px;background:#111936f5;box-shadow:0 10px 50px #020517b0}
  #result strong{display:block;font-size:20px;margin-bottom:6px}#result.won{border-color:#ffe089;background:linear-gradient(140deg,#4a3676,#101933 75%);box-shadow:0 0 38px #ffcc6638,0 12px 42px #020517aa}
  .won strong{color:#ffe29a}.won:before{content:'✦  ★  ✦';color:#ffd065;text-shadow:0 0 18px #ffb34a;font-size:26px}
  footer button:first-child{background:var(--accent);color:#101833;border-color:transparent}
  @media(prefers-reduced-motion:reduce){*,*:before{animation:none!important;transition:none!important}progress::-webkit-progress-value{transition:none}}
  </style><body class="${mode}">
  <h2>${playtestModes[mode][0]}</h2><select aria-label="Phiên bản chơi thử"></select><p></p><output></output><progress></progress>
  <article><div id="beat"></div><main></main><div id="result" hidden><strong></strong><span></span></div><div id="effects" aria-hidden="true"></div></article>
  <footer><button>Chơi lại</button> <button id="csv" disabled>Tải kết quả CSV</button></footer>
  <section aria-live="polite">Chơi hết một ván để xem kết quả A/B.</section>
  <details><summary style="cursor:pointer">10 ván gần nhất</summary><div style="white-space:pre-line;line-height:1.8;font-size:12px">Chưa có ván kết thúc.</div></details>
  <small>Đổi A/B sẽ bắt đầu ván mới trên cùng bàn ban đầu. Chỉ tính ván đã kết thúc. <span id="storage" role="status">Hãy tải CSV trước khi đóng bản chơi thử.</span></small>
  <script>(${runPlaytest.toString()})(${JSON.stringify(mode)},${seed},${embedded})<\/script></html>`;
}

// Keep storage in the dashboard so the sandbox needs no same-origin access.
function connectPlaytestHistory(frame, select, report, signal) {
  const scope = [report.platform, report.reviews.game_id, report.country, report.ranking_type];
  window.addEventListener('message', event => {
    const data = event.data;
    const mode = select.value, seed = report.seed;
    if (event.source !== frame.contentWindow || data?.mode !== mode || data.seed !== seed) return;
    if (!['playtest-ready', 'playtest-run'].includes(data.type)) return;
    const key = 'playtest:v1:' + JSON.stringify([...scope, mode, seed]);
    const reply = {type:'playtest-history', mode, seed, saved:false};
    try {
      const runs = JSON.parse(localStorage.getItem(key) || '[]');
      if (!Array.isArray(runs) || !runs.every(r => r?.mode === mode && r.seed === seed && ['A','B'].includes(r.variant))) {
        throw new Error('Invalid playtest history');
      }
      if (data.type === 'playtest-ready') reply.runs = runs.slice(-200);
      else {
        if (data.run?.mode !== mode || data.run.seed !== seed) return;
        localStorage.setItem(key, JSON.stringify([...runs, data.run].slice(-200)));
      }
      reply.saved = true;
    } catch {
      // The in-memory session and CSV remain available if storage is blocked or full.
    }
    frame.contentWindow.postMessage(reply, '*');
  }, {signal});
}

let playtestController;
function resetPlaytest() {
  playtestController?.abort();
  const output = document.getElementById('playtestOutput');
  output.replaceChildren();
  output.hidden = true;
  document.getElementById('playtestStatus').textContent = '';
  document.getElementById('buildPlaytest').disabled = true;
}

async function buildPlaytest() {
  resetPlaytest();
  const controller = playtestController = new AbortController();
  const status = document.getElementById('playtestStatus');
  status.textContent = 'Đang đọc lịch sử, đánh giá và sự kiện…';
  try {
    const params = chartParams(currentActiveModalGame);
    const response = await fetch(`/api/intelligence/prototype/${encodeURIComponent(currentActiveModalGameId)}?${params}`, {signal:controller.signal});
    const report = await response.json();
    if (!response.ok) throw new Error(typeof report.detail === 'string' ? report.detail : 'Không đọc được dữ liệu.');
    if (controller.signal.aborted) return;
    status.textContent = '';
    if (typeof pausePrototypeGame === 'function') pausePrototypeGame();
    renderPlaytest(report);
  } catch (error) {
    if (!controller.signal.aborted) status.textContent = error.message;
  } finally {
    if (!controller.signal.aborted) document.getElementById('buildPlaytest').disabled = false;
  }
}

function renderPlaytest(r) {
  const output = document.getElementById('playtestOutput');
  const t = r.trend, reviews = r.reviews;
  const move = m => m ? `${m.gain > 0 ? '+' : ''}${m.gain} bậc trong ${m.days} ngày (${m.start} → ${m.end})` : 'Cần thêm một lần quan sát';
  const complaints = reviews.after.categories.filter(c => c.mentions).sort((a,b) => b.mentions-a.mentions).slice(0,3);
  const link = url => /^https?:\/\//i.test(url || '') ? `<a class="text-cyan-300 underline" target="_blank" rel="noopener noreferrer" href="${escHtml(url)}">Nguồn</a>` : '';
  output.hidden = false;
  output.innerHTML = `<div class="grid grid-cols-1 md:grid-cols-2 gap-4 text-slate-300 leading-relaxed">
    <div class="space-y-3 min-w-0">
      <h4 class="text-white font-bold text-sm">${escHtml(r.title)} · ${escHtml(r.country.toUpperCase())}</h4>
      <p>${escHtml(r.platform)} / ${escHtml(r.ranking_type)} · ${r.start} → ${r.end}<br>${r.points.length}/30 ngày có dữ liệu</p>
      <div class="p-3 rounded-xl bg-slate-950 space-y-1"><b class="text-cyan-300">Vị thế trong mẫu</b>
      ${t ? `<p>Đỉnh #${t.best} · Top 10 trong ${t.top10}/${t.count} ngày có BXH</p><p>Gần nhất ${move(t.last_move)}</p><p>Biến động lớn nhất ${move(t.largest_move)}</p>` : '<p>Chỉ có kết quả tìm kiếm hoặc mẫu hoạt động. Chưa có BXH để tính xu hướng.</p>'}
      <details><summary class="cursor-pointer">Đối chiếu từng ngày</summary>${r.points.map(p => `<p>${p.snapshot_date} · #${p.rank} · ${escHtml(p.rank_source)} ${link(p.source_url)}</p>`).join('')}</details></div>
      <div class="p-3 rounded-xl bg-slate-950 space-y-1"><b class="text-cyan-300">Phản hồi người chơi</b>
      <p>${[reviews.before,reviews.after].map(p => `${p.start} → ${p.end} · ${p.reviews ? `${p.negative_reviews}/${p.reviews} đánh giá tiêu cực` : 'Chưa có đánh giá'}`).join('<br>')}</p>
      <p>${reviews.has_comparison ? `Chênh lệch ${reviews.negative_delta_pp} điểm % trong mẫu.` : 'Cần ít nhất 5 đánh giá mỗi kỳ để so sánh.'}</p>
      ${complaints.map(c => `<details><summary class="cursor-pointer">${escHtml(c.label)} · ${c.mentions} lượt nhắc</summary>${c.quotes.map(q => `<p>${escHtml(q.text)} ${link(q.source_url)}</p>`).join('')}</details>`).join('')}
      <p class="text-slate-400">${escHtml(reviews.note)}</p></div>
      <div><b class="text-cyan-300">Mốc sự kiện trong kỳ</b>${r.events.map(e => `<p>${e.event_date} · ${escHtml(e.title)} ${link(e.source_url)}</p>`).join('') || '<p>Chưa có mốc được ghi nhận.</p>'}</div>
      <p>Nhãn gameplay · ${escHtml(r.tags.mechanics.join(', ') || 'Chưa có')}<br>Kiếm tiền · ${escHtml(r.tags.monetization.join(', ') || 'Chưa xác minh')} ${link(r.tags.source_url)}</p>
      <div id="playtestPlan" class="bg-indigo-950 rounded-xl p-3 space-y-2"></div>
    </div>
    <div class="min-w-0 space-y-2"><p class="text-amber-200">Mẫu gợi ý theo ${escHtml(r.basis)} · ${escHtml(r.genre || 'Chưa rõ thể loại')}. Đây là giả thuyết thiết kế để thử nghiệm.</p>
    <select aria-label="Đổi mẫu gameplay" class="bg-slate-900 p-2 rounded-lg w-full">${Object.entries(playtestModes).map(([key, value]) => `<option value="${key}">${value[0]}</option>`).join('')}</select>
    <iframe sandbox="allow-scripts allow-downloads" title="Bản chơi thử" class="w-full rounded-xl border border-indigo-400/30" height="700"></iframe>
    <div class="flex gap-2 flex-wrap"><button class="bg-emerald-700 rounded-lg p-2">Tải game HTML</button><button class="bg-slate-700 rounded-lg p-2">Tải phân tích JSON</button></div></div></div>`;
  const select = output.querySelector('select');
  const frame = output.querySelector('iframe');
  connectPlaytestHistory(frame, select, r, playtestController.signal);
  select.value = r.mode;
  const generate = () => {
    const mode = select.value;
    const [, loop, pacing, test] = playtestModes[mode];
    const offer = {
      prism: 'gợi ý một cặp sau ba lần lật sai',
      garden: 'nhân đôi sản lượng sau lần thu hoạch đầu tiên',
      orbit: 'chơi tiếp một lần sau khi hết giờ'
    }[mode];
    output.querySelector('#playtestPlan').innerHTML = `<b class="text-indigo-200">Thiết kế thử nghiệm · ${loop}</b><p>${pacing}</p><p>${test}</p>
      <b class="block text-indigo-200">Giả thuyết kiếm tiền cho prototype</b>
      <p>Thử cho người chơi chọn xem quảng cáo để ${offer}. Đo tỷ lệ chọn xem. So sánh tỷ lệ bắt đầu ván tiếp theo với nhóm không nhận đề nghị này.</p>`;
    frame.srcdoc = playtestPage(mode, r.seed, true);
  };
  function download(content, type, filename) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([content], {type}));
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  const [game, report] = output.querySelectorAll('button');
  game.onclick = () => download(playtestPage(select.value, r.seed), 'text/html;charset=utf-8', `${select.value}-${r.seed}.html`);
  report.onclick = () => download(JSON.stringify({...r, selectedMode:select.value, design:playtestModes[select.value]},null,2), 'application/json', `research-${r.seed}.json`);
  select.onchange = generate;
  generate();
  output.scrollIntoView({block:'nearest'});
}

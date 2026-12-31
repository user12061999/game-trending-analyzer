/* Game intelligence modal and estimated revenue history */
// --- MODAL SUB-TABS NAVIGATION & MOBILE SPECIALIZATION ---
let currentActiveModalGame = null;
let currentActiveModalGameTitle = "";
let currentActiveModalGamePlatform = "mobile";
let currentActiveModalGameGenre = "RPG";
let currentActiveModalGameStoreUrl = "";
let currentActiveModalGameDesc = "";
let currentActiveModalHistory = [];
let modalRequestId = 0;
let currentModalSubTab = "deconstruct";
let reviewsRequestId = 0;

function switchModalSubTab(tabName) {
  currentModalSubTab = tabName;
  const subTabs = ['deconstruct', 'playprototype', 'unityplugin', 'overview', 'artprompts', 'adscript', 'gdd', 'reviews', 'aso', 'liveops'];
  subTabs.forEach(t => {
    const btn = document.getElementById(`modalSubTabBtn-${t}`);
    const content = document.getElementById(`modalSubTabContent-${t}`);
    if (!btn || !content) return;
    if (t === tabName) {
      if (t === 'deconstruct') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-lg shadow-emerald-900/40 shrink-0";
      } else if (t === 'playprototype') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-gradient-to-r from-violet-600 to-indigo-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-lg shadow-violet-900/40 shrink-0";
      } else if (t === 'unityplugin') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-gradient-to-r from-purple-600 to-indigo-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-lg shadow-purple-900/40 shrink-0";
      } else if (t === 'overview') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-lg shadow-emerald-900/40 shrink-0";
      } else if (t === 'artprompts') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-gradient-to-r from-fuchsia-600 to-pink-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-lg shadow-fuchsia-900/40 shrink-0";
      } else if (t === 'adscript') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-gradient-to-r from-rose-600 to-orange-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-lg shadow-rose-900/40 shrink-0";
      } else if (t === 'gdd') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-gradient-to-r from-cyan-600 to-teal-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-lg shadow-cyan-900/40 shrink-0";
      } else if (t === 'reviews') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-pink-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-md shrink-0";
      } else if (t === 'aso') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-emerald-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-md shrink-0";
      } else if (t === 'liveops') {
        btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-amber-600 text-white flex items-center gap-1.5 transition-all cursor-pointer font-bold shadow-md shrink-0";
      }
      content.classList.remove('hidden');
    } else {
      btn.className = "modal-subtab-btn px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 flex items-center gap-1.5 transition-all cursor-pointer font-semibold shrink-0";
      content.classList.add('hidden');
    }
  });

  if (tabName !== 'playprototype' && typeof pausePrototypeGame === 'function') {
    pausePrototypeGame();
  }

  if (tabName === 'deconstruct') loadModalDeconstruct();
  if (tabName === 'playprototype') initOrResumePrototype();
  if (tabName === 'unityplugin') loadModalUnityPlugin();
  if (tabName === 'overview') {
    if (currentActiveModalGameId) {
      loadGameRevenueHistory(currentActiveModalGameId, sensorChartDays || 30);
    }
    if (currentActiveModalHistory && currentActiveModalHistory.length > 0) {
      renderModalTrendChart(currentActiveModalHistory, (currentActiveModalGamePlatform || '').includes('pc'));
    }
  }
  if (tabName === 'artprompts') loadModalArtPrompts();
  if (tabName === 'adscript') loadModalAdScript();
  if (tabName === 'gdd') loadModalGDD();
  if (tabName === 'reviews') loadModalReviews(currentActiveModalGameId, currentActiveModalGameTitle, currentActiveModalGamePlatform);
  if (tabName === 'aso') loadModalASO(currentActiveModalGameId, currentActiveModalGameTitle, currentActiveModalGameGenre);
  if (tabName === 'liveops') loadModalLiveOps(currentActiveModalGameId, currentActiveModalGameTitle);
  lucide.createIcons();
}

function clearReviewAnalysis(message) {
  document.getElementById('reviewsMetaSummary').innerText = message;
  document.getElementById('reviewsAvgRating').innerText = '--';
  for (const [key, label] of [['Pos', '🟢 Tích cực'], ['Neu', '🟡 Trung lập'], ['Neg', '🔴 Tiêu cực']]) {
    document.getElementById(`sentimentBar${key}`).style.width = '0%';
    document.getElementById(`sentiment${key}Label`).innerText = `${label}: --`;
  }
  const empty = '<p class="text-[11px] text-slate-500">Chưa có dữ liệu đánh giá thật để phân tích.</p>';
  document.getElementById('churnDriversList').innerHTML = empty;
  document.getElementById('retentionHooksList').innerHTML = empty;
  document.getElementById('sampleReviewsGrid').replaceChildren();
  document.getElementById('attackCoreOpportunity').innerText = '--';
  document.getElementById('attackStepsList').replaceChildren();
  document.getElementById('attackMarketingHook').innerText = '';
}

async function loadModalReviews(gameId, title, platform) {
  const requestId = ++reviewsRequestId;
  const modalId = modalRequestId;
  const isCurrent = () => requestId === reviewsRequestId && modalId === modalRequestId;
  const metaSum = document.getElementById('reviewsMetaSummary');
  clearReviewAnalysis('Đang tải và phân tích đánh giá từ người chơi...');
  document.getElementById('reviewsRatingLabel').innerText = 'Đánh giá:';
  try {
    const res = await fetch(`/api/mobile/reviews/${encodeURIComponent(gameId)}?title=${encodeURIComponent(title || '')}&platform=${encodeURIComponent(platform || 'mobile')}`);
    if (!res.ok) throw new Error('Không tải được đánh giá từ máy chủ. Hãy mở lại mục Review để thử lại.');
    const data = await res.json();
    if (!isCurrent()) return;
    if (data.status !== 'ok') {
      clearReviewAnalysis(data.message || 'Không tải được dữ liệu đánh giá.');
      return;
    }

    const s = data.sentiment || {};
    const pos = s.positive_percentage || 0;
    const neu = s.neutral_percentage || 0;
    const neg = s.negative_percentage || 0;
    document.getElementById('sentimentBarPos').style.width = `${pos}%`;
    document.getElementById('sentimentBarNeu').style.width = `${neu}%`;
    document.getElementById('sentimentBarNeg').style.width = `${neg}%`;
    document.getElementById('sentimentPosLabel').innerText = `🟢 Tích cực: ${pos}% (${s.positive_count || 0})`;
    document.getElementById('sentimentNeuLabel').innerText = `🟡 Trung lập: ${neu}% (${s.neutral_count || 0})`;
    document.getElementById('sentimentNegLabel').innerText = `🔴 Tiêu cực: ${neg}% (${s.negative_count || 0})`;

    const churnList = document.getElementById('churnDriversList');
    const hooksList = document.getElementById('retentionHooksList');
    const reviewsGrid = document.getElementById('sampleReviewsGrid');

    metaSum.innerText = `Dựa trên ${data.total_reviews_analyzed} đánh giá mới nhất từ ${data.review_source || 'store'}. `
      + 'Tỷ lệ mỗi nhóm = số đánh giá có nhắc tới nhóm đó (theo từ khóa). ' + (data.note || '');
    document.getElementById('reviewsRatingLabel').innerText = data.is_steam_vote_mapping ? 'Khuyên chơi:' : 'Đánh giá TB:';
    document.getElementById('reviewsAvgRating').innerText = data.is_steam_vote_mapping ? `${pos}%` : `${data.average_rating} ⭐`;

    churnList.innerHTML = (data.churn_drivers || []).map(c => {
      let badge = 'bg-amber-500/20 text-amber-400 border-amber-500/30';
      if (c.severity === 'CRITICAL') badge = 'bg-rose-500/20 text-rose-400 border-rose-500/30';
      return `
        <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold text-white">${escHtml(c.category)}</span>
            <span class="text-[10px] px-2 py-0.5 rounded font-bold border ${badge}">${escHtml(c.severity)} · ${c.mentions} đánh giá (${c.frequency_pct}%)</span>
          </div>
          <p class="text-[11px] text-slate-300 leading-relaxed">${escHtml(c.description)}</p>
          <div class="text-[10px] text-rose-300/80 italic bg-rose-950/20 p-1.5 rounded border border-rose-500/20">"${escHtml(c.sample_quote)}"</div>
        </div>`;
    }).join('') || '<p class="text-[11px] text-slate-500">Không phát hiện nhóm phàn nàn nào trong các đánh giá tiêu cực.</p>';

    hooksList.innerHTML = (data.retention_hooks || []).map(h => `
      <div class="p-3 rounded-xl bg-slate-950 border border-emerald-500/20 space-y-1">
        <div class="flex items-center justify-between">
          <span class="text-xs font-bold text-emerald-300">${escHtml(h.category)}</span>
          <span class="text-[10px] text-amber-400 font-bold">${h.mentions} đánh giá (${h.frequency_pct}%)</span>
        </div>
        <p class="text-[11px] text-slate-400 leading-relaxed">${escHtml(h.description)}</p>
        <p class="text-[10px] text-emerald-300/70 italic">"${escHtml(h.sample_quote)}"</p>
      </div>`).join('') || '<p class="text-[11px] text-slate-500">Không phát hiện nhóm điểm mạnh nào trong các đánh giá tích cực.</p>';

    const pb = data.studio_attack_playbook;
    document.getElementById('attackCoreOpportunity').innerText = pb ? pb.core_opportunity : 'Chưa đủ đánh giá tiêu cực để đề xuất chiến lược.';
    document.getElementById('attackStepsList').innerHTML = (pb?.actionable_steps || []).map(st => `
      <div class="flex items-start gap-2 text-xs">
        <span class="text-emerald-400 font-bold">✔</span>
        <div><strong class="text-white">${escHtml(st.step)}:</strong> <span class="text-slate-300">${escHtml(st.detail)}</span>
        <div class="text-[10px] text-slate-500">${escHtml(st.evidence || '')}</div></div>
      </div>`).join('');
    document.getElementById('attackMarketingHook').innerText = pb ? `📢 Khẩu hiệu đề xuất: "${pb.marketing_hook}"` : '';

    reviewsGrid.innerHTML = (data.sample_reviews || []).map(r => {
      const starColor = r.rating >= 4 ? 'text-amber-400' : 'text-rose-400';
      return `
        <div class="p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] space-y-1">
          <div class="flex items-center justify-between">
            <span class="${starColor} font-bold">${data.is_steam_vote_mapping ? (r.rating >= 4 ? '👍 Khuyên chơi' : '👎 Không khuyên chơi') : `⭐ ${Number(r.rating)}/5`}${!data.is_steam_vote_mapping && r.title ? ' - ' + escHtml(r.title) : ''}</span>
            <span class="text-[10px] text-slate-500">${escHtml(r.author || 'User')}${r.version ? ' (' + escHtml(r.version) + ')' : ''}</span>
          </div>
          <p class="text-slate-300 leading-snug line-clamp-3">${escHtml(r.content)}</p>
          ${/^https:\/\/(steamcommunity\.com|store\.steampowered\.com)\//.test(r.source_url || '') ? `<a href="${escHtml(r.source_url)}" target="_blank" rel="noopener noreferrer" class="text-indigo-300 underline">Xem nguồn Steam</a>` : ''}
        </div>`;
    }).join('');

    lucide.createIcons();
  } catch (err) {
    if (isCurrent()) clearReviewAnalysis('Không tải được đánh giá. Hãy mở lại mục Review để thử lại.');
  }
}

async function loadModalASO(gameId, title, genre) {
  try {
    const res = await fetch(`/api/mobile/aso/${encodeURIComponent(gameId)}?title=${encodeURIComponent(title || '')}&genre=${encodeURIComponent(genre || 'RPG')}`);
    const data = await res.json();

    document.getElementById('asoHealthScore').innerText = `${data.aso_health_score} / 100`;
    document.getElementById('asoBrandName').innerText = data.brand_name || title;
    document.getElementById('asoTagline').innerText = data.tagline || 'Chưa cài đặt Subtitle phụ';

    const lenBadge = document.getElementById('asoTitleLenBadge');
    lenBadge.innerText = `${data.title_length} / 30 ký tự ${data.title_length <= 30 ? '✅ Chuẩn' : '⚠️ Vượt quá'}`;
    lenBadge.className = data.title_length <= 30 ? 'px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-400' : 'px-2 py-0.5 rounded text-[10px] font-bold bg-amber-500/20 text-amber-400';

    // Keywords Density Table
    const kwBody = document.getElementById('asoKeywordsTableBody');
    kwBody.innerHTML = (data.top_keywords || []).map(k => `
      <tr class="hover:bg-slate-900/60">
        <td class="py-2 px-3 font-semibold text-white">${k.keyword}</td>
        <td class="py-2 px-3">${k.count} lần</td>
        <td class="py-2 px-3 font-bold text-indigo-400">${k.density_percentage}%</td>
        <td class="py-2 px-3"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${k.status === 'Tối ưu' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-amber-500/20 text-amber-400'}">${k.status}</span></td>
      </tr>
    `).join('');

    // Target Keyword Opportunities
    const targetList = document.getElementById('asoTargetKeywordsList');
    targetList.innerHTML = (data.recommended_keywords || []).map(k => `
      <span class="px-2.5 py-1 rounded-lg bg-indigo-500/10 text-indigo-300 border border-indigo-500/30 text-xs font-semibold">
        + ${k}
      </span>
    `).join('');

    // Suggested formulas
    const f = data.suggested_formula || {};
    document.getElementById('asoFormulaIos').innerText = f.ios_formula || '--';
    document.getElementById('asoFormulaAndroid').innerText = f.android_formula || '--';

    // Strategic advice
    const advBox = document.getElementById('asoAdviceContainer');
    advBox.innerHTML = (data.aso_advice || []).map(ad => `
      <div class="text-[11px] p-2.5 rounded-lg bg-slate-950 border border-slate-800 text-slate-300">${ad}</div>
    `).join('');

    lucide.createIcons();
  } catch (err) {
    console.error("Error loading ASO data:", err);
  }
}

async function loadModalLiveOps(gameId, title) {
  try {
    const res = await fetch(`/api/mobile/liveops/${encodeURIComponent(gameId)}?title=${encodeURIComponent(title || '')}`);
    const data = await res.json();

    document.getElementById('liveopsVersion').innerText = data.current_version || 'N/A';
    document.getElementById('liveopsReleaseDate').innerText = `Ngày: ${data.latest_release_date || 'N/A'}`;
    document.getElementById('liveopsCadence').innerText = data.update_cadence_days == null ? 'N/A' : `${data.update_cadence_days} ngày / lần`;
    document.getElementById('liveopsNextUpdate').innerText = data.next_expected_update || 'Chưa có nguồn xác nhận';
    document.getElementById('liveopsRevenueSpike').innerText = data.revenue_impact?.estimated_revenue_spike || 'N/A';

    const evtBadge = document.getElementById('liveopsEventTypeBadge');
    evtBadge.innerText = data.primary_event_type || 'Bản cập nhật';
    // Complete class names let the offline Tailwind build include every event color.
    const eventColors = {
      indigo: 'bg-indigo-500/20 text-indigo-400 border-indigo-500/30',
      rose: 'bg-rose-500/20 text-rose-400 border-rose-500/30',
      amber: 'bg-amber-500/20 text-amber-400 border-amber-500/30',
      purple: 'bg-purple-500/20 text-purple-400 border-purple-500/30',
      emerald: 'bg-emerald-500/20 text-emerald-400 border-emerald-500/30',
    };
    evtBadge.className = `px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${eventColors[data.event_color] || eventColors.rose}`;

    document.getElementById('liveopsReleaseNotes').innerText = data.release_notes || 'Không có mô tả chi tiết.';

    // Timeline
    const tlList = document.getElementById('liveopsTimelineList');
    tlList.innerHTML = (data.event_timeline || []).map(item => `
      <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-start justify-between gap-3">
        <div>
          <div class="flex items-center gap-2">
            <span class="text-xs font-bold text-white">${escHtml(item.version)}</span>
            <span class="text-[10px] text-slate-400">(${escHtml(item.date)})</span>
            <span class="text-[10px] px-2 py-0.5 rounded font-semibold bg-indigo-500/20 text-indigo-400">${escHtml(item.type)}</span>
          </div>
          <p class="text-[11px] text-slate-300 mt-1">${escHtml(item.highlight)}</p>
        </div>
        <span class="text-[10px] font-bold px-2 py-1 rounded bg-rose-500/20 text-rose-300 border border-rose-500/30 whitespace-nowrap">${item.revenue_spike}</span>
      </div>
    `).join('');

    document.getElementById('liveopsTacticalAdvice').innerText = data.studio_tactical_takeaway || '--';

    lucide.createIcons();
  } catch (err) {
    console.error("Error loading LiveOps data:", err);
  }
}

// --- GAME INTELLIGENCE MODAL ---
let currentModalScreenshots = [];
let currentLightboxIdx = 0;

async function loadGameScreenshots(gameId, game, requestId) {
  const strip = document.getElementById('modalScreenshotsStrip');
  const badge = document.getElementById('modalScreenshotsSourceBadge');
  if (!strip) return;

  currentModalScreenshots = [];
  if (badge) badge.textContent = 'Đang tải...';
  strip.innerHTML = `
    <div class="h-28 w-44 rounded-lg bg-slate-800/70 animate-pulse shrink-0"></div>
    <div class="h-28 w-44 rounded-lg bg-slate-800/70 animate-pulse shrink-0"></div>
    <div class="h-28 w-44 rounded-lg bg-slate-800/70 animate-pulse shrink-0"></div>
  `;

  try {
    const params = new URLSearchParams({platform:game.platform, country:game.country, limit:8});
    const res = await fetch(`/api/game/${encodeURIComponent(gameId)}/screenshots?${params}`);
    const data = await res.json();
    if (requestId !== modalRequestId) return;

    const shots = Array.isArray(data.screenshots) ? data.screenshots : [];
    currentModalScreenshots = shots;

    if (shots.length === 0) {
      if (badge) badge.textContent = 'Không có ảnh';
      strip.innerHTML = `<p class="text-[11px] text-slate-500 py-2">${escHtml(data.note || 'Chưa lấy được ảnh gameplay cho tựa game này.')}</p>`;
      return;
    }

    if (badge) {
      badge.textContent = `${data.source || 'Store'} · ${shots.length} ảnh`;
    }
    strip.innerHTML = shots.map((url, idx) => `
      <button type="button" onclick="openScreenshotLightbox(${idx})" class="group relative h-28 sm:h-32 shrink-0 rounded-xl overflow-hidden border border-slate-700/80 hover:border-indigo-400 bg-slate-900 cursor-zoom-in transition-all focus:outline-none">
        <img src="${escHtml(url)}" alt="Gameplay ${idx + 1}" loading="lazy" class="h-full w-auto max-w-[260px] object-cover group-hover:scale-105 transition-transform duration-200" onerror="this.closest('button').style.display='none'">
      </button>
    `).join('');
  } catch (err) {
    console.error('Error loading screenshots:', err);
    if (requestId !== modalRequestId) return;
    if (badge) badge.textContent = 'Lỗi tải ảnh';
    strip.innerHTML = '<p class="text-[11px] text-slate-500 py-2">Không tải được ảnh gameplay từ cửa hàng.</p>';
  }
}

function openScreenshotLightbox(idx) {
  if (!currentModalScreenshots.length) return;
  currentLightboxIdx = (idx + currentModalScreenshots.length) % currentModalScreenshots.length;
  const lb = document.getElementById('screenshotLightboxModal');
  const img = document.getElementById('screenshotLightboxImg');
  const counter = document.getElementById('screenshotLightboxCounter');
  if (!lb || !img) return;
  img.src = currentModalScreenshots[currentLightboxIdx];
  if (counter) counter.textContent = `${currentLightboxIdx + 1} / ${currentModalScreenshots.length}`;
  lb.classList.remove('hidden');
  lucide.createIcons();
}

function stepScreenshotLightbox(delta) {
  if (!currentModalScreenshots.length) return;
  openScreenshotLightbox(currentLightboxIdx + delta);
}

function closeScreenshotLightbox() {
  document.getElementById('screenshotLightboxModal')?.classList.add('hidden');
}

window.addEventListener('keydown', (e) => {
  const lb = document.getElementById('screenshotLightboxModal');
  if (!lb || lb.classList.contains('hidden')) return;
  if (e.key === 'Escape') closeScreenshotLightbox();
  else if (e.key === 'ArrowLeft') stepScreenshotLightbox(-1);
  else if (e.key === 'ArrowRight') stepScreenshotLightbox(1);
});

async function openGameModal(gameId, chart = {}, preview = false, review = false) {
  if (!gameId || gameId === 'undefined' || gameId === 'null') {
    showToast('Không tìm thấy thông tin tựa game này.');
    return;
  }
  const requestId = ++modalRequestId;
  const params = chartParams(chart);
  currentActiveModalGameId = gameId;
  currentActiveModalGame = null;
  resetResearchNotes();
  resetPlaytest();
  const modal = document.getElementById('gameDetailModal');
  const profile = document.getElementById('modalGameProfile');
  const loading = document.getElementById('modalGameLoading');
  profile.hidden = true;
  loading.hidden = false;
  loading.textContent = 'Đang tải hồ sơ game…';
  modal.classList.remove('hidden');
  modal.firstElementChild.scrollTop = 0;
  document.getElementById('modalExperiments').open = false;
  switchModalSubTab(null);
  document.getElementById('modalAiResultCard').classList.add('hidden');
  resetGameAnalysis();

  try {
    const res = await fetch(`/api/game/${encodeURIComponent(gameId)}?${params}`);
    const data = await res.json();
    if (requestId !== modalRequestId) return;
    if (!res.ok || !data.game || String(data.game.game_id) !== String(gameId)) {
      showToast('Không tìm thấy thông tin tựa game này.');
      closeGameModal();
      return;
    }

    const g = data.game;
    if (chart.target_date) g.target_date = chart.target_date;
    renderGameDNA(data.dna);
    setupGameplayClassifier(g, requestId, review, data.dna, data.gameplay_scan);
    if (review) {
      const classifier = document.getElementById('gameplayClassifier');
      classifier.parentElement.open = classifier.open = true;
    }
    const stats = data.stats || {};
    const history = data.history || [];

    currentActiveModalGame = g;
    modalAnalysisScope = {game_id:g.game_id, platform:g.platform, country:g.country,
      ranking_type:g.ranking_type, target_date:params.get('target_date') || g.snapshot_date};
    loadGameScreenshots(gameId, g, requestId);
    setupResearchNotes(g);
    if (typeof loadUnifiedFootprint === 'function') loadUnifiedFootprint(gameId, g, requestId);
    document.getElementById('buildPlaytest').disabled = false;
    currentActiveModalGameTitle = g.title || '';
    currentActiveModalGamePlatform = g.platform || 'mobile';
    currentActiveModalGameGenre = g.genre || '';
    currentActiveModalGameStoreUrl = g.store_url || '';
    currentActiveModalGameDesc = g.description || '';
    currentActiveModalHistory = history;
    document.getElementById('deepseekGameHeading').textContent = `DeepSeek · ${g.title}`;

    document.getElementById('modalGameTitle').innerText = g.title;
    const devEl = document.getElementById('modalGameDeveloper');
    if (devEl) {
      devEl.innerHTML = g.developer
        ? `Studio: <button type="button" onclick="openPublisherFromModal()" class="text-indigo-300 hover:text-indigo-200 underline cursor-pointer">${escHtml(g.developer)}</button>`
        : 'Studio: N/A';
    }
    const icon = document.getElementById('modalGameIcon');
    icon.hidden = !g.icon_url;
    if (g.icon_url) icon.src = g.icon_url;
    document.getElementById('modalGameGenre').innerText = g.genre || 'Chưa rõ thể loại';
    document.getElementById('modalGamePrice').innerText = g.price || 'Chưa có giá';
    document.getElementById('modalGameScore').innerText = `⭐ ${formatRating(g.score)}`;
    document.getElementById('modalChartContext').textContent = `${g.platform} · ${g.country.toUpperCase()} · ${g.ranking_type} · ${g.rank_label} · Ghi nhận ${g.snapshot_date} · ${stats.days_tracked} ngày theo dõi`;
    document.getElementById('modalGameStoreLink').classList.toggle('hidden', !g.store_url);
    document.getElementById('modalGameStoreLink').href = g.store_url || '#';

    isCurrentModalInWatchlist = !!g.is_in_watchlist;
    updateModalWatchlistButton(isCurrentModalInWatchlist);

    const isPC = (g.platform || '').includes('pc');
    const badge = document.getElementById('modalGamePlatformBadge');
    badge.innerText = isPC ? 'PC Steam' : 'Mobile Store';
    badge.className = isPC 
      ? 'text-[10px] font-semibold px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-400'
      : 'text-[10px] font-semibold px-2 py-0.5 rounded-full bg-pink-500/20 text-pink-400';

    document.getElementById('modalStatCurrentRank').innerText = `#${g.rank}`;
    document.getElementById('modalStatBestRank').innerText = `#${stats.best_rank || g.rank}`;
    document.getElementById('modalStatAvgRank').innerText = `#${stats.avg_rank || g.rank}`;
    document.getElementById('modalStatPeakCCU').innerText = isPC 
      ? (stats.peak_ccu == null ? 'N/A' : `${stats.peak_ccu.toLocaleString()} CCU`)
      : (g.installs_source === 'store_reported' && g.estimated_downloads || 'N/A');

    loading.hidden = true;
    profile.hidden = false;
    if (typeof Chart !== 'undefined') renderModalTrendChart(history, isPC);

    const tbody = document.getElementById('modalHistoryTableBody');
    tbody.innerHTML = history.slice().reverse().map(h => {
      const delta = rankMovementBadge(h);

      return `
        <tr>
          <td class="py-2 px-3 text-slate-300 font-medium">${h.snapshot_date}</td>
           <td class="py-2 px-3 font-bold text-indigo-400">${h.rank == null ? 'Thiếu dữ liệu' : '#' + h.rank}</td>
           <td class="py-2 px-3 text-slate-300">${isPC && h.player_count != null ? h.player_count.toLocaleString() : 'N/A'}</td>
          <td class="py-2 px-3">${delta}</td>
        </tr>
      `;
    }).join('');

    lucide.createIcons();
    if (preview && requestId === modalRequestId) {
      const experiments = document.getElementById('modalExperiments');
      experiments.open = true;
      experiments.scrollIntoView({block: 'start'});
      buildPlaytest();
    }
  } catch (err) {
    if (requestId !== modalRequestId) return;
    loading.textContent = 'Không tải được hồ sơ game. Hãy đóng và mở lại.';
    console.error("Error opening game modal:", err);
  }
}

function closeGameModal() {
  modalRequestId++;
  resetGameAnalysis();
  resetResearchNotes();
  resetPlaytest();
  closeScreenshotLightbox();
  document.getElementById('gameDetailModal').classList.add('hidden');
  if (typeof pausePrototypeGame === 'function') {
    pausePrototypeGame();
  }
}

function toggleAiCard() {
  document.getElementById('modalAiResultCard').classList.toggle('hidden');
}

let modalAnalysisScope = null;
let analysisVersion = 0;

function setAnalysisBusy(busy) {
  for (const id of ['deepseekAnalyzeButton','deepseekTopic','deepseekDays']) {
    document.getElementById(id).disabled = busy;
  }
}

function clearGameAnalysis() {
  analysisVersion++;
  setAnalysisBusy(false);
  const result = document.getElementById('deepseekAnalysisResult');
  result.classList.add('hidden');
  result.replaceChildren();
  document.getElementById('deepseekAnalysisStatus').textContent = '';
}

function resetGameAnalysis() {
  modalAnalysisScope = null;
  clearGameAnalysis();
  document.getElementById('deepseekHistory').replaceChildren();
  const archive = document.getElementById('deepseekArchive');
  archive.open = false;
  archive.ontoggle = () => {
    if (archive.open) loadDeepSeekHistory().catch(error => showToast(error.message));
  };
  for (const id of ['deepseekTopic','deepseekDays']) document.getElementById(id).onchange = clearGameAnalysis;
}

async function loadDeepSeekHistory() {
  if (!currentActiveModalGame) return;
  const requestId = modalRequestId;
  const query = new URLSearchParams({ game_id: currentActiveModalGameId, platform: currentActiveModalGame.platform,
    country: currentActiveModalGame.country, ranking_type: currentActiveModalGame.ranking_type });
  const response = await fetch('/api/deepseek/history?' + query);
  if (!response.ok) throw new Error('Không tải được lịch sử phân tích.');
  const items = await response.json();
  if (requestId !== modalRequestId) return;
  document.getElementById('deepseekHistory').replaceChildren(new Option(items.length ? 'Chọn bản phân tích đã lưu' : 'Chưa có bản đã lưu', ''),
    ...items.map(item => new Option(`${item.created_at} · ${item.topic} · ${item.days} ngày · ${item.model}`, item.id)));
}

async function loadDeepSeekHistoryEntry() {
  if (document.getElementById('deepseekAnalyzeButton').disabled) return;
  const id = document.getElementById('deepseekHistory').value;
  if (!id) { showToast('Chọn bản phân tích đã lưu.'); return; }
  clearGameAnalysis();
  const version = analysisVersion;
  try {
    const response = await fetch('/api/deepseek/history/' + encodeURIComponent(id));
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || 'Không mở được bản phân tích.');
    if (version !== analysisVersion) return;
    renderDeepSeekResult(data);
    document.getElementById('deepseekAnalysisStatus').textContent = 'Đang xem bản đã lưu · không gọi API';
  } catch (error) { if (version === analysisVersion) showToast(error.message); }
}

function renderDeepSeekResult(data) {
  const result = document.getElementById('deepseekAnalysisResult');
  const analysis = data.analysis || {};
  const list = value => (Array.isArray(value) ? value : [value]).filter(Boolean)
    .map(item => `<li class="ml-4 list-disc">${escHtml(item)}</li>`).join('') || '<li class="ml-4 list-disc text-slate-500">Chưa có</li>';
  result.classList.remove('hidden');
  if (data.status !== 'success') {
    result.innerHTML = `<p class="text-amber-300">${escHtml(data.message || 'Không thể phân tích DeepSeek.')}</p>`;
    return;
  }
  const evidence = new Map((data.evidence || []).map(item => [item.id, item]));
  const evidenceAnchor = id => 'deepseek-evidence-' + id.replace(/[^a-zA-Z0-9_-]/g, '-');
  const findings = (analysis.findings || []).map(value => {
    const item = typeof value === 'object' && value ? value : { text: String(value), kind: 'hypothesis', evidence_ids: [] };
    const refs = (item.evidence_ids || []).filter(id => evidence.has(id));
    return `<li class="p-2 border-b border-slate-800"><span class="${item.kind === 'observation' ? 'text-emerald-300' : 'text-amber-300'}">${item.kind === 'observation' ? 'Nhận định có dẫn chứng' : 'Giả thuyết cần kiểm chứng'}</span><p>${escHtml(item.text || '')}</p><div class="flex gap-2 flex-wrap mt-1">${refs.map(id => `<a class="text-cyan-300 underline" href="#${evidenceAnchor(id)}">${escHtml(id)}</a>`).join('') || '<span class="text-slate-500">Chưa có dẫn chứng cụ thể</span>'}</div></li>`;
  }).join('');
  const coverage = (data.history_coverage || []).map(window => `${window.days_observed}/${window.days} ngày có snapshot`).join(' · ');
  const sourceList = [...evidence.values()].map(item => `<details id="${evidenceAnchor(item.id)}" class="p-2 rounded bg-slate-900"><summary class="cursor-pointer text-cyan-300">${escHtml(item.id)} · ${escHtml(item.date || '')}${item.data?.rank != null ? ' · #' + Number(item.data.rank) : ''}</summary><pre class="whitespace-pre-wrap text-slate-300 mt-2">${escHtml(JSON.stringify(item.data, null, 2))}</pre>${/^https?:\/\//i.test(item.source_url || '') ? `<a class="text-indigo-300 underline" href="${escHtml(item.source_url)}" target="_blank" rel="noopener noreferrer">Mở nguồn gốc</a>` : '<p class="text-slate-500">Dữ liệu đã lưu chưa có URL nguồn.</p>'}</details>`).join('');
  result.innerHTML = `<div class="p-3 rounded-xl bg-slate-950 border border-cyan-500/20"><b class="text-cyan-300">Tóm tắt</b><p class="mt-1 text-slate-300 leading-relaxed">${escHtml(analysis.summary || '')}</p><p class="mt-2 text-slate-400">${escHtml(data.period ? `${data.period.start} → ${data.period.end}` : '')} · ${escHtml(coverage)}</p></div>
    <div class="grid grid-cols-1 md:grid-cols-2 gap-3"><div class="p-3 rounded-xl bg-slate-950 border border-slate-800"><b class="text-emerald-300">Phát hiện / giả thuyết</b><ul class="mt-1 text-slate-300 space-y-1">${findings || '<li>Chưa có nhận định.</li>'}</ul></div><div class="p-3 rounded-xl bg-slate-950 border border-slate-800"><b class="text-indigo-300">Hành động đề xuất</b><ul class="mt-1 text-slate-300 space-y-1">${list(analysis.actions)}</ul></div></div>
    <div class="p-3 rounded-xl bg-slate-950 border border-amber-500/20"><b class="text-amber-300">Dữ liệu còn thiếu</b><ul class="mt-1 text-slate-300 space-y-1">${list(analysis.data_gaps)}</ul><p class="mt-2 text-slate-500">Độ tin cậy do AI tự đánh giá: ${escHtml(analysis.confidence || 'Chưa đủ dữ liệu')} · ${escHtml(data.from_history ? 'Bản đã lưu; không gọi API.' : (data.cache_hit ? 'Kết quả cache, không gọi API.' : 'Đã gọi DeepSeek theo yêu cầu.'))}</p><p class="text-slate-400 mt-1">Liên kết dẫn chứng giúp đối chiếu dữ liệu; nhận định AI và quan hệ nhân quả vẫn cần kiểm tra.</p></div>
    <details class="p-3 rounded-xl bg-slate-950 border border-slate-800" open><summary class="font-bold cursor-pointer">Dữ liệu làm dẫn chứng (${evidence.size})</summary><div class="space-y-2 max-h-80 overflow-y-auto mt-2">${sourceList || '<p>Chưa có dẫn chứng trong kỳ đã chọn.</p>'}</div></details>`;
}

async function requestDeepSeekAnalysis() {
  if (!modalAnalysisScope || document.getElementById('deepseekAnalyzeButton').disabled) return;
  const topic = document.getElementById('deepseekTopic')?.value;
  const status = document.getElementById('deepseekAnalysisStatus');
  if (!topic) { showToast('Hãy chọn chủ đề cần phân tích.'); return; }
  clearGameAnalysis();
  const version = analysisVersion;
  setAnalysisBusy(true);
  status.textContent = `Đang phân tích ${currentActiveModalGameTitle}…`;
  try {
    const response = await fetch('/api/deepseek/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...modalAnalysisScope, topic, days: Number(document.getElementById('deepseekDays').value), force_refresh: true }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message || 'DeepSeek không thể phân tích.');
    if (version !== analysisVersion) return;
    renderDeepSeekResult(data);
    status.textContent = data.status === 'success' ? `Đã phân tích ${currentActiveModalGameTitle}` : '';
    if (data.status === 'success' && document.getElementById('deepseekArchive').open) {
      loadDeepSeekHistory().catch(error => showToast(error.message));
    }
  } catch (error) {
    if (version === analysisVersion) status.textContent = error.message;
  } finally {
    if (version === analysisVersion) setAnalysisBusy(false);
  }
}

// Request AI Deconstruction
async function requestAiDeconstruct() {
  if (!currentActiveModalGameId) return;

  const btn = document.getElementById('btnAiDeconstruct');
  const card = document.getElementById('modalAiResultCard');
  const content = document.getElementById('modalAiContent');
  const badge = document.getElementById('modalAiSourceBadge');

  btn.disabled = true;
  btn.innerHTML = '<i data-lucide="loader-2" class="w-4 h-4 animate-spin text-amber-300"></i><span>AI Đang Phân Tích & Bóc Tách Gameplay...</span>';
  lucide.createIcons();

  card.classList.remove('hidden');
  content.innerHTML = `
    <div class="py-8 text-center space-y-3">
      <div class="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-purple-400"></div>
      <p class="text-xs text-purple-300">Đang quét cơ chế cốt lõi, mô hình kiếm tiền và chân dung người chơi...</p>
    </div>
  `;

  try {
    const res = await fetch('/api/ai/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ game_id: currentActiveModalGameId, ...Object.fromEntries(chartParams(currentActiveModalGame)) })
    });
    const data = await res.json();
    btn.disabled = false;
    btn.innerHTML = '<i data-lucide="sparkles" class="w-4 h-4 text-amber-300"></i><span>🤖 Bóc Tách & Phân Tích Chuyên Sâu Bằng AI (AI Game Deconstruct)</span>';

    if (data.error) {
      content.innerHTML = `<p class="text-rose-400">${data.error}</p>`;
      return;
    }

    badge.innerText = data.source === 'gemini' ? `✨ Nguồn: Google ${data.model || 'Gemini'}` : '⚡ Nguồn: Hệ tri thức nội bộ (không dùng LLM)';
    const a = data.analysis;

    content.innerHTML = `
      <div class="p-3.5 rounded-xl bg-purple-950/30 border border-purple-500/20">
        <h5 class="font-bold text-purple-300 flex items-center gap-1.5 mb-1">
          <i data-lucide="repeat" class="w-3.5 h-3.5"></i> 1. Vòng Lặp Trải Nghiệm Cốt Lõi (Core Gameplay Loop & Retention)
        </h5>
        <p class="text-slate-300 leading-relaxed">${escHtml(a.core_loop || 'N/A')}</p>
      </div>

      <div class="p-3.5 rounded-xl bg-emerald-950/30 border border-emerald-500/20">
        <h5 class="font-bold text-emerald-300 flex items-center gap-1.5 mb-1">
          <i data-lucide="credit-card" class="w-3.5 h-3.5"></i> 2. Kiến Trúc Kiếm Tiền (Monetization Architecture)
        </h5>
        <p class="text-slate-300 leading-relaxed">${escHtml(a.monetization || 'N/A')}</p>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div class="p-3.5 rounded-xl bg-sky-950/30 border border-sky-500/20">
          <h5 class="font-bold text-sky-300 flex items-center gap-1.5 mb-1">
            <i data-lucide="users" class="w-3.5 h-3.5"></i> 3. Chân Dung Người Chơi (Target Audience)
          </h5>
          <p class="text-slate-300 leading-relaxed">${escHtml(a.player_persona || 'N/A')}</p>
        </div>
        <div class="p-3.5 rounded-xl bg-amber-950/30 border border-amber-500/20">
          <h5 class="font-bold text-amber-300 flex items-center gap-1.5 mb-1">
            <i data-lucide="zap" class="w-3.5 h-3.5"></i> 4. Lợi Thế Cạnh Tranh (Competitive Edge)
          </h5>
          <p class="text-slate-300 leading-relaxed">${escHtml(a.competitive_edge || 'N/A')}</p>
        </div>
      </div>

      <div class="p-3.5 rounded-xl bg-indigo-950/30 border border-indigo-500/20">
        <h5 class="font-bold text-indigo-300 flex items-center gap-1.5 mb-1">
          <i data-lucide="lightbulb" class="w-3.5 h-3.5"></i> 5. Bài Học Đắt Giá Cho Game Dev / Studio Việt Nam
        </h5>
        <div class="text-slate-300 whitespace-pre-line leading-relaxed font-mono text-[11px]">${escHtml(a.actionable_takeaways || 'N/A')}</div>
      </div>
    `;
    const evidence = document.createElement('div');
    evidence.className = 'p-3 border border-amber-500/30 rounded-xl text-amber-200 space-y-2';
    const note = document.createElement('p'); note.textContent = data.evidence_note || ''; evidence.append(note);
    for (const item of data.evidence || []) {
      const row = document.createElement('p'); row.textContent = item.text;
      if (/^https?:\/\//.test(item.source_url || '')) {
        const link = document.createElement('a'); link.href = item.source_url; link.textContent = ' · Nguồn dữ liệu'; link.target = '_blank'; link.rel = 'noopener noreferrer'; row.append(link);
      }
      evidence.append(row);
    }
    content.prepend(evidence);
    content.querySelectorAll('h5').forEach(h => { const label = document.createElement('small'); label.textContent = ' · Giả thuyết'; h.append(label); });
    lucide.createIcons();
  } catch (err) {
    btn.disabled = false;
    btn.innerHTML = '<i data-lucide="sparkles" class="w-4 h-4 text-amber-300"></i><span>🤖 Phân Tích Chuyên Sâu Bằng AI (AI Game Deconstruct)</span>';
    content.innerHTML = '<p class="text-rose-400">Lỗi khi gọi phân tích AI.</p>';
  }
}

// --- ESTIMATED REVENUE HISTORY (rank-based model) ---
let currentSensorRevenueHistoryData = null;
let sensorChartMode = 'daily'; // 'daily' or 'cumulative'
let sensorChartDays = 30;
let sensorTowerChartInstance = null;
let currentUnityImporterScriptText = '';

async function loadModalUnityPlugin() {
  const codeDisplay = document.getElementById('unityImporterCodeDisplay');
  if (!codeDisplay) return;
  if (currentUnityImporterScriptText) {
    codeDisplay.textContent = currentUnityImporterScriptText;
    return;
  }
  codeDisplay.textContent = '// Đang tải mã nguồn GameRadarImporter.cs từ máy chủ...';
  try {
    const res = await fetch('/api/unity/importer-script');
    if (!res.ok) throw new Error('Không thể tải script');
    const text = await res.text();
    currentUnityImporterScriptText = text;
    codeDisplay.textContent = text;
  } catch (err) {
    console.error('Error loading Unity importer script:', err);
    codeDisplay.textContent = '// Lỗi khi kết nối API tải GameRadarImporter.cs. Vui lòng thử lại sau.';
  }
}

function copyUnityImporterCode() {
  const codeDisplay = document.getElementById('unityImporterCodeDisplay');
  const code = (codeDisplay && codeDisplay.textContent) ? codeDisplay.textContent : currentUnityImporterScriptText;
  if (!code || code.startsWith('// Lỗi') || code.startsWith('// Đang')) {
    showToast('Chưa tải được mã nguồn script.');
    return;
  }
  navigator.clipboard.writeText(code).then(() => {
    showToast('Đã sao chép mã nguồn GameRadarImporter.cs vào clipboard!');
  }).catch(() => {
    showToast('Không thể truy cập clipboard.');
  });
}

async function loadGameRevenueHistory(gameId, days = 30) {
  if (!gameId) return;
  sensorChartDays = days;
  const loadingEl = document.getElementById('sensorRevenueLoading');
  if (loadingEl) loadingEl.classList.remove('hidden');

  try {
    const params = chartParams(currentActiveModalGame);
    params.set('days', days);
    const res = await fetch(`/api/game/${encodeURIComponent(gameId)}/revenue-history?${params}`);
    if (!res.ok) throw new Error('API error');
    const data = await res.json();
    currentSensorRevenueHistoryData = data;
    renderSensorTowerDashboard(data);
  } catch (err) {
    console.error('Error loading revenue history:', err);
  } finally {
    if (loadingEl) loadingEl.classList.add('hidden');
  }
}

function setSensorChartMode(mode) {
  sensorChartMode = mode;
  const btnDaily = document.getElementById('btnSensorModeDaily');
  const btnCum = document.getElementById('btnSensorModeCumulative');
  if (btnDaily && btnCum) {
    if (mode === 'daily') {
      btnDaily.className = 'px-2.5 py-1 rounded-lg font-bold bg-emerald-600 text-white transition-all cursor-pointer';
      btnCum.className = 'px-2.5 py-1 rounded-lg font-medium text-slate-400 hover:text-white transition-all cursor-pointer';
    } else {
      btnCum.className = 'px-2.5 py-1 rounded-lg font-bold bg-emerald-600 text-white transition-all cursor-pointer';
      btnDaily.className = 'px-2.5 py-1 rounded-lg font-medium text-slate-400 hover:text-white transition-all cursor-pointer';
    }
  }
  if (currentSensorRevenueHistoryData) {
    renderSensorTowerChart(currentSensorRevenueHistoryData);
  }
}

function changeSensorDays(days) {
  sensorChartDays = days;
  [7, 14, 30].forEach(d => {
    const btn = document.getElementById(`btnSensorDays${d}`);
    if (!btn) return;
    if (d === days) {
      btn.className = 'px-2 py-1 rounded-lg font-bold bg-slate-800 text-emerald-400 border border-emerald-500/30 transition-all cursor-pointer';
    } else {
      btn.className = 'px-2 py-1 rounded-lg font-medium text-slate-400 hover:text-white transition-all cursor-pointer';
    }
  });
  if (currentActiveModalGameId) {
    loadGameRevenueHistory(currentActiveModalGameId, days);
  }
}

function renderSensorTowerDashboard(data) {
  if (!data) return;
  const s = data.metrics_summary || {};
  const l = data.lifecycle || {};
  const t = data.tier_breakdown || {};

  // Metrics
  const elRev30d = document.getElementById('sensorRev30d');
  if (elRev30d) elRev30d.innerText = s.total_revenue_formatted || '--';
  const elRevAvg = document.getElementById('sensorRevDailyAvg');
  if (elRevAvg) elRevAvg.innerText = s.average_daily_revenue_formatted || '--';
  const elDl30d = document.getElementById('sensorDl30d');
  if (elDl30d) elDl30d.innerText = s.total_downloads_formatted || '--';
  const elDlAvg = document.getElementById('sensorDlDailyAvg');
  if (elDlAvg) elDlAvg.innerText = s.average_daily_downloads_formatted || '--';
  const elArpu = document.getElementById('sensorArpu');
  if (elArpu) elArpu.innerText = s.revenue_per_install_formatted ? `${s.revenue_per_install_formatted} / tải` : 'N/A';
  const elScore = document.getElementById('sensorMonetizationScore');
  if (elScore) elScore.innerText = 'N/A';

  // WoW Growth Badge
  const dq = data.data_quality || {};
  const elNote = document.getElementById('sensorDataQualityNote');
  if (elNote && dq.note) elNote.innerText = `⚠️ ${dq.note} (Độ phủ dữ liệu thật: ${dq.coverage_pct}%)`;

  const elGrowth = document.getElementById('sensorRevGrowthBadge');
  if (elGrowth && dq.has_reliable_wow === false) {
    elGrowth.innerText = 'WoW: chưa đủ dữ liệu';
    elGrowth.className = 'px-2 py-0.5 rounded text-[10px] font-bold bg-slate-500/10 text-slate-400 border border-slate-500/20';
  } else if (elGrowth) {
    const wow = s.wow_growth_pct || 0;
    const sign = wow >= 0 ? '+' : '';
    elGrowth.innerText = `${sign}${wow}% WoW`;
    if (wow >= 0) {
      elGrowth.className = 'px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20';
    } else {
      elGrowth.className = 'px-2 py-0.5 rounded text-[10px] font-bold bg-rose-500/10 text-rose-400 border border-rose-500/20';
    }
  }

  // Lifecycle
  const elLifeBadge = document.getElementById('sensorLifecycleBadge');
  if (elLifeBadge) elLifeBadge.innerText = l.phase || 'Bình thường';
  const elLifeDesc = document.getElementById('sensorLifecycleDesc');
  if (elLifeDesc) elLifeDesc.innerText = l.description || '';

  // Country Tiers
  if (t.tier_1) {
    const t1 = t.tier_1;
    const el = document.getElementById('sensorTier1Rev');
    if (el) el.innerText = t1.revenue_formatted;
    const elDl = document.getElementById('sensorTier1Dl');
    if (elDl) elDl.innerText = t1.downloads_formatted;
    const elArpu = document.getElementById('sensorTier1Arpu');
    if (elArpu) elArpu.innerText = `$${t1.arpu}`;
    const elShare = document.getElementById('sensorTier1Share');
    if (elShare) elShare.innerText = `${t1.share_pct}%`;
  }
  if (t.tier_2) {
    const t2 = t.tier_2;
    const el = document.getElementById('sensorTier2Rev');
    if (el) el.innerText = t2.revenue_formatted;
    const elDl = document.getElementById('sensorTier2Dl');
    if (elDl) elDl.innerText = t2.downloads_formatted;
    const elArpu = document.getElementById('sensorTier2Arpu');
    if (elArpu) elArpu.innerText = `$${t2.arpu}`;
    const elShare = document.getElementById('sensorTier2Share');
    if (elShare) elShare.innerText = `${t2.share_pct}%`;
  }
  if (t.tier_3) {
    const t3 = t.tier_3;
    const el = document.getElementById('sensorTier3Rev');
    if (el) el.innerText = t3.revenue_formatted;
    const elDl = document.getElementById('sensorTier3Dl');
    if (elDl) elDl.innerText = t3.downloads_formatted;
    const elArpu = document.getElementById('sensorTier3Arpu');
    if (elArpu) elArpu.innerText = `$${t3.arpu}`;
    const elShare = document.getElementById('sensorTier3Share');
    if (elShare) elShare.innerText = `${t3.share_pct}%`;
  }

  // Chart
  renderSensorTowerChart(data);
  lucide.createIcons();
}

function renderSensorTowerChart(data) {
  const canvas = document.getElementById('sensorTowerRevenueChart');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  if (sensorTowerChartInstance) sensorTowerChartInstance.destroy();

  const timeline = data.timeline || [];
  const labels = timeline.map(d => d.display_date);

  let revData, dlData, revLabel, dlLabel;
  if (sensorChartMode === 'cumulative') {
    revData = timeline.map(d => d.cumulative_revenue);
    dlData = timeline.map(d => d.cumulative_downloads);
    revLabel = 'Doanh Thu Lũy Kế ($)';
    dlLabel = 'Lượt Tải Lũy Kế';
  } else {
    revData = timeline.map(d => d.daily_revenue);
    dlData = timeline.map(d => d.daily_downloads);
    revLabel = 'Doanh Thu Ngày ($)';
    dlLabel = 'Lượt Tải Ngày';
  }

  sensorTowerChartInstance = new Chart(ctx, {
    data: {
      labels: labels,
      datasets: [
        {
          type: 'line',
          label: revLabel,
          data: revData,
          borderColor: '#10b981',
          backgroundColor: 'rgba(16, 185, 129, 0.12)',
          borderWidth: 2.5,
          fill: true,
          tension: 0.35,
          pointRadius: timeline.map(d => d.is_estimated ? 0 : (timeline.length > 20 ? 3 : 4)),
          pointHoverRadius: 6,
          segment: {
            borderDash: c => (timeline[c.p0DataIndex]?.is_estimated || timeline[c.p1DataIndex]?.is_estimated) ? [5, 4] : undefined
          },
          yAxisID: 'yRev'
        },
        {
          type: sensorChartMode === 'cumulative' ? 'line' : 'bar',
          label: dlLabel,
          data: dlData,
          borderColor: '#06b6d4',
          backgroundColor: sensorChartMode === 'cumulative' ? 'rgba(6, 182, 212, 0.1)' : timeline.map(d => d.is_estimated ? 'rgba(6, 182, 212, 0.12)' : 'rgba(6, 182, 212, 0.4)'),
          borderWidth: sensorChartMode === 'cumulative' ? 2 : 1,
          borderRadius: 4,
          fill: sensorChartMode === 'cumulative',
          tension: 0.35,
          pointRadius: sensorChartMode === 'cumulative' ? 2 : 0,
          yAxisID: 'yDl'
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: {
          grid: { color: 'rgba(255, 255, 255, 0.04)' },
          ticks: { color: '#94a3b8', font: { size: 10 } }
        },
        yRev: {
          type: 'linear',
          position: 'left',
          grid: { color: 'rgba(255, 255, 255, 0.05)' },
          ticks: {
            color: '#10b981',
            font: { size: 10 },
            callback: function(val) {
              if (val >= 1000000) return '$' + (val / 1000000).toFixed(1) + 'M';
              if (val >= 1000) return '$' + (val / 1000).toFixed(0) + 'K';
              return '$' + val;
            }
          }
        },
        yDl: {
          type: 'linear',
          position: 'right',
          grid: { drawOnChartArea: false },
          ticks: {
            color: '#06b6d4',
            font: { size: 10 },
            callback: function(val) {
              if (val >= 1000000) return (val / 1000000).toFixed(1) + 'M';
              if (val >= 1000) return (val / 1000).toFixed(0) + 'K';
              return val;
            }
          }
        }
      },
      plugins: {
        legend: {
          labels: { color: '#cbd5e1', font: { size: 11, weight: 'bold' } }
        },
        tooltip: {
          callbacks: {
            label: function(context) {
              const label = context.dataset.label || '';
              const val = context.parsed.y;
              if (context.dataset.yAxisID === 'yRev') {
                return ` ${label}: $${val.toLocaleString()}`;
              }
              return ` ${label}: ${val.toLocaleString()} lượt`;
            },
            footer: function(items) {
              const d = timeline[items[0]?.dataIndex];
              if (!d) return '';
              const src = {snapshot: 'Thứ hạng crawl thật', interpolated: 'Nội suy giữa 2 lần crawl', carried: 'Giữ thứ hạng gần nhất', assumed: 'Chưa có dữ liệu crawl'}[d.data_source] || d.data_source;
              return `Rank #${d.rank} · ${src}`;
            }
          }
        }
      }
    }
  });
}

function renderModalTrendChart(history, isPC) {
  const ctx = document.getElementById('gameModalChart').getContext('2d');
  if (modalChartInstance) modalChartInstance.destroy();

  const labels = history.map(h => h.snapshot_date);
  const rankData = history.map(h => h.rank);
  const ccuData = history.map(h => h.player_count ?? null);

  const datasets = [{
    label: 'Thứ Hạng (Rank)',
    data: rankData,
    borderColor: '#6366f1',
    backgroundColor: 'rgba(99, 102, 241, 0.15)',
    borderWidth: 2.5,
    fill: true,
    tension: 0.35,
    yAxisID: 'y'
  }];

  if (isPC && Math.max(...ccuData) > 0) {
    datasets.push({
      label: 'Người chơi (CCU)',
      data: ccuData,
      borderColor: '#10b981',
      borderDash: [5, 5],
      borderWidth: 2,
      tension: 0.35,
      yAxisID: 'y1'
    });
  }

  modalChartInstance = new Chart(ctx, {
    type: 'line',
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: {
        x: {
          grid: { color: 'rgba(255, 255, 255, 0.05)' },
          ticks: { color: '#94a3b8', font: { size: 10 } }
        },
        y: {
          type: 'linear',
          display: true,
          position: 'left',
          reverse: true,
          grid: { color: 'rgba(255, 255, 255, 0.05)' },
          ticks: { color: '#6366f1', font: { size: 10 } }
        },
        y1: {
          type: 'linear',
          display: isPC && Math.max(...ccuData) > 0,
          position: 'right',
          grid: { drawOnChartArea: false },
          ticks: { color: '#10b981', font: { size: 10 } }
        }
      },
      plugins: {
        legend: { labels: { color: '#cbd5e1', font: { size: 11 } } }
      }
    }
  });
}

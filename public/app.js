/* ==========================================================================
   反重力 × Muse 情报早报 — 前端主逻辑（零依赖原生 ES6）
   ========================================================================== */

(function () {
  'use strict';

  const STORAGE_KEYS = {
    THEME: 'daily_briefing_theme',
    READ_IDS: 'daily_briefing_read_ids_v1',
    SAVED_IDS: 'daily_briefing_saved_ids_v1',
    LOCAL_MUSE_PREFIX: 'daily_briefing_local_muse_'
  };

  // 全局状态
  const state = {
    indexData: null,
    currentDate: null,
    baseBriefing: null,
    briefing: null,
    isLocalMuseMode: false,
    sourceFilter: 'all', // all | resonance | antigravity | muse | saved
    sectionFilter: 'all', // all | <section.id>
    readIds: new Set(),
    savedIds: new Set(),
    isSubmitting: false
  };

  // DOM 缓存
  const els = {
    metaThemeColor: document.getElementById('metaThemeColor'),
    brandEdition: document.getElementById('brandEdition'),
    themeToggleBtn: document.getElementById('themeToggleBtn'),
    openMuseModalBtn: document.getElementById('openMuseModalBtn'),
    dateSelect: document.getElementById('dateSelect'),
    sourceStatusPills: document.getElementById('sourceStatusPills'),
    noticeBanner: document.getElementById('noticeBanner'),
    mastheadDate: document.getElementById('mastheadDate'),
    mastheadUpdated: document.getElementById('mastheadUpdated'),
    mastheadTitle: document.getElementById('mastheadTitle'),
    statsGrid: document.getElementById('statsGrid'),
    statTotal: document.getElementById('statTotal'),
    statResonance: document.getElementById('statResonance'),
    statAntigravity: document.getElementById('statAntigravity'),
    statMuse: document.getElementById('statMuse'),
    executiveBriefCard: document.getElementById('executiveBriefCard'),
    executiveBriefModel: document.getElementById('executiveBriefModel'),
    executiveBriefText: document.getElementById('executiveBriefText'),
    highlightsSection: document.getElementById('highlightsSection'),
    highlightsList: document.getElementById('highlightsList'),
    sourceFilterBar: document.getElementById('sourceFilterBar'),
    sectionTabs: document.getElementById('sectionTabs'),
    feedContainer: document.getElementById('feedContainer'),
    footerProgress: document.getElementById('footerProgress'),
    museModalBackdrop: document.getElementById('museModalBackdrop'),
    museModalDateBadge: document.getElementById('museModalDateBadge'),
    closeMuseModalBtn: document.getElementById('closeMuseModalBtn'),
    cancelMuseModalBtn: document.getElementById('cancelMuseModalBtn'),
    clearMuseInputBtn: document.getElementById('clearMuseInputBtn'),
    museTextInput: document.getElementById('museTextInput'),
    museCharCount: document.getElementById('museCharCount'),
    submitMuseBtn: document.getElementById('submitMuseBtn'),
    submitMuseSpinner: document.getElementById('submitMuseSpinner'),
    submitMuseLabel: document.getElementById('submitMuseLabel'),
    resetMuseBtn: document.getElementById('resetMuseBtn'),
    toastContainer: document.getElementById('toastContainer'),
    backToTopBtn: document.getElementById('backToTopBtn')
  };

  /* ------------------------------------------------------------------------
     初始化入口
     ------------------------------------------------------------------------ */
  function init() {
    loadPersistedMarks();
    bindEvents();
    registerServiceWorker();
    loadIndexAndInitialBriefing();
  }

  function loadPersistedMarks() {
    try {
      const readRaw = localStorage.getItem(STORAGE_KEYS.READ_IDS);
      if (readRaw) {
        JSON.parse(readRaw).forEach((id) => state.readIds.add(id));
      }
      const savedRaw = localStorage.getItem(STORAGE_KEYS.SAVED_IDS);
      if (savedRaw) {
        JSON.parse(savedRaw).forEach((id) => state.savedIds.add(id));
      }
    } catch (_err) {
      // 忽略本地存储异常
    }
  }

  function persistMarks() {
    try {
      // 保留最近 1500 条已读记录，防止无限增长
      const readArr = Array.from(state.readIds).slice(-1500);
      const savedArr = Array.from(state.savedIds).slice(-1500);
      localStorage.setItem(STORAGE_KEYS.READ_IDS, JSON.stringify(readArr));
      localStorage.setItem(STORAGE_KEYS.SAVED_IDS, JSON.stringify(savedArr));
    } catch (_err) {
      // 忽略配额异常
    }
  }

  function registerServiceWorker() {
    if ('serviceWorker' in navigator) {
      window.addEventListener('load', () => {
        navigator.serviceWorker.register('./sw.js').catch(() => {
          // 静默容错（例如 file:// 协议直接打开时）
        });
      });
    }
  }

  /* ------------------------------------------------------------------------
     事件绑定
     ------------------------------------------------------------------------ */
  function bindEvents() {
    // 主题切换
    els.themeToggleBtn.addEventListener('click', toggleTheme);

    // 日期切换
    els.dateSelect.addEventListener('change', (e) => {
      const nextDate = e.target.value;
      if (nextDate && nextDate !== state.currentDate) {
        loadBriefingForDate(nextDate);
      }
    });

    // 统计卡片快捷筛选
    els.statsGrid.addEventListener('click', (e) => {
      const card = e.target.closest('.stat-card');
      if (!card) return;
      const filter = card.dataset.filter;
      if (filter) {
        setSourceFilter(filter);
        els.sourceFilterBar.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    });

    // 来源筛选条
    els.sourceFilterBar.addEventListener('click', (e) => {
      const btn = e.target.closest('.filter-pill');
      if (!btn) return;
      setSourceFilter(btn.dataset.source || 'all');
    });

    // 板块横向标签
    els.sectionTabs.addEventListener('click', (e) => {
      const tab = e.target.closest('.section-tab');
      if (!tab) return;
      setSectionFilter(tab.dataset.section || 'all');
      tab.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
    });

    // 导读卡片跳转
    els.highlightsList.addEventListener('click', (e) => {
      const card = e.target.closest('.highlight-card');
      if (!card) return;
      const categoryId = card.dataset.categoryId || '';
      const titleText = card.dataset.title || '';
      jumpToHighlight(categoryId, titleText);
    });

    // 顶部来源状态药丸（「待融合 Muse」点击弹出融合窗）
    els.sourceStatusPills.addEventListener('click', (e) => {
      if (e.target.closest('[data-action="open-muse"]')) {
        openMuseModal();
      }
    });

    // 正文卡片交互（事件委托：已读、收藏、外链自动已读、空态操作）
    els.feedContainer.addEventListener('click', (e) => {
      const toggleReadBtn = e.target.closest('[data-action="toggle-read"]');
      if (toggleReadBtn) {
        const id = toggleReadBtn.dataset.itemId;
        if (id) toggleRead(id);
        return;
      }

      const toggleSaveBtn = e.target.closest('[data-action="toggle-save"]');
      if (toggleSaveBtn) {
        const id = toggleSaveBtn.dataset.itemId;
        if (id) toggleSave(id);
        return;
      }

      const extLink = e.target.closest('[data-mark-read-id]');
      if (extLink) {
        const id = extLink.dataset.markReadId;
        if (id && !state.readIds.has(id)) {
          state.readIds.add(id);
          persistMarks();
          renderFeed();
          updateFooterProgress();
        }
        return;
      }

      if (e.target.closest('[data-action="reset-filters"]')) {
        state.sourceFilter = 'all';
        state.sectionFilter = 'all';
        renderControlsAndFeed();
        return;
      }

      if (e.target.closest('[data-action="open-muse"]')) {
        openMuseModal();
      }
    });

    // Muse 模态窗
    els.openMuseModalBtn.addEventListener('click', openMuseModal);
    els.closeMuseModalBtn.addEventListener('click', closeMuseModal);
    els.cancelMuseModalBtn.addEventListener('click', closeMuseModal);
    els.museModalBackdrop.addEventListener('click', (e) => {
      if (e.target === els.museModalBackdrop) {
        closeMuseModal();
      }
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !els.museModalBackdrop.classList.contains('hidden')) {
        closeMuseModal();
      }
    });

    els.museTextInput.addEventListener('input', updateCharCount);
    els.clearMuseInputBtn.addEventListener('click', () => {
      els.museTextInput.value = '';
      updateCharCount();
      els.museTextInput.focus();
    });

    els.submitMuseBtn.addEventListener('click', handleMuseSubmit);
    els.resetMuseBtn.addEventListener('click', handleMuseReset);

    // 回到顶部
    window.addEventListener('scroll', () => {
      const shouldShow = window.scrollY > 420;
      els.backToTopBtn.classList.toggle('hidden', !shouldShow);
    }, { passive: true });

    els.backToTopBtn.addEventListener('click', () => {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  /* ------------------------------------------------------------------------
     主题切换
     ------------------------------------------------------------------------ */
  function toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme') || 'light';
    const next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    if (els.metaThemeColor) {
      els.metaThemeColor.setAttribute('content', next === 'dark' ? '#111315' : '#0F5C63');
    }
    try {
      localStorage.setItem(STORAGE_KEYS.THEME, next);
    } catch (_err) {}
  }

  /* ------------------------------------------------------------------------
     数据加载：index.json 与 briefings/<date>.json
     ------------------------------------------------------------------------ */
  async function loadIndexAndInitialBriefing() {
    showSkeleton();
    try {
      const indexData = await fetchJson('./data/index.json');
      state.indexData = indexData;
      renderDateSelector(indexData);

      const urlParams = new URLSearchParams(window.location.search);
      const requestedDate = urlParams.get('date');
      const availableDates = Array.isArray(indexData.dates) ? indexData.dates.map((d) => d.date) : [];
      const targetDate =
        (requestedDate && availableDates.includes(requestedDate) && requestedDate) ||
        indexData.latest_date ||
        availableDates[0];

      if (!targetDate) {
        renderErrorState('暂无早报数据', '未在 data/index.json 中找到任何日期记录，请先生成当日早报。');
        return;
      }

      els.dateSelect.value = targetDate;
      await loadBriefingForDate(targetDate);
    } catch (err) {
      renderErrorState(
        '早报索引加载失败',
        `无法读取 ./data/index.json（${err.message || '网络异常'}）。请确认已通过本地服务或 HTTP 服务器打开页面。`
      );
    }
  }

  async function refreshIndexSilently() {
    try {
      const indexData = await fetchJson('./data/index.json');
      state.indexData = indexData;
      renderDateSelector(indexData);
      if (state.currentDate) {
        els.dateSelect.value = state.currentDate;
      }
    } catch (_err) {
      // 忽略静默刷新错误
    }
  }

  async function loadBriefingForDate(date) {
    state.currentDate = date;
    state.sourceFilter = 'all';
    state.sectionFilter = 'all';
    showSkeleton();

    try {
      const data = await fetchJson(`./data/briefings/${encodeURIComponent(date)}.json`);
      state.baseBriefing = normalizeBriefing(data);

      // 若该日期存在静态降级本地融合快照，自动叠加显示
      const localMerged = readLocalMuseBriefing(date);
      if (localMerged && (!state.baseBriefing.sources_present.includes('muse'))) {
        state.briefing = normalizeBriefing(localMerged);
        state.isLocalMuseMode = true;
      } else {
        state.briefing = state.baseBriefing;
        state.isLocalMuseMode = false;
      }

      renderAll();
    } catch (err) {
      renderErrorState(
        `无法加载 ${date} 的早报`,
        `请求 ./data/briefings/${date}.json 失败（${err.message || '网络异常'}）。`
      );
    }
  }

  async function fetchJson(url) {
    const sep = url.includes('?') ? '&' : '?';
    const res = await fetch(`${url}${sep}_t=${Date.now()}`, {
      headers: { Accept: 'application/json' }
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return res.json();
  }

  function normalizeBriefing(raw) {
    const sections = Array.isArray(raw && raw.sections) ? raw.sections : [];
    const normalizedSections = sections.map((sec) => ({
      id: sec.id || 'general',
      emoji: sec.emoji || sec.icon || '📰',
      name: sec.name || sec.label || '综合动态',
      kind: (sec.kind || sec.layout) === 'github' || sec.id === 'github-trending' ? 'github' : 'news',
      items: Array.isArray(sec.items) ? sec.items.map((item, idx) => ({
        id: item.id || `${sec.id || 'sec'}-${idx}`,
        title: item.title || item.repo || '未命名条目',
        summary: item.summary || '',
        why_matters: item.why_matters || '',
        source_name: item.source_name || '',
        url: item.url || '',
        origin: item.origin || 'antigravity',
        origin_label: item.origin_label || getDefaultOriginLabel(item.origin),
        muse_note: item.muse_note || '',
        rank: item.rank,
        repo: item.repo || '',
        badge: item.badge || ''
      })) : []
    }));

    const stats = computeStats(normalizedSections, raw && raw.stats);
    const sourcesPresent = Array.isArray(raw && raw.sources_present) && raw.sources_present.length
      ? raw.sources_present.slice()
      : deriveSourcesPresent(stats);

    return {
      date: (raw && raw.date) || state.currentDate || '',
      title: (raw && raw.title) || `${(raw && raw.date) || ''} 每日情报早报`,
      generated_at: (raw && raw.generated_at) || '',
      executive_brief: (raw && raw.executive_brief) || '',
      ai_refined_by: (raw && raw.ai_refined_by) || '',
      sources_present: sourcesPresent,
      stats,
      highlights: Array.isArray(raw && raw.highlights) ? raw.highlights.slice(0, 3) : [],
      sections: normalizedSections
    };
  }

  function computeStats(sections, fallbackStats) {
    let total = 0;
    let resonance = 0;
    let antigravity = 0;
    let muse = 0;
    sections.forEach((sec) => {
      sec.items.forEach((item) => {
        total += 1;
        if (item.origin === 'resonance') resonance += 1;
        else if (item.origin === 'muse') muse += 1;
        else antigravity += 1;
      });
    });

    if (total === 0 && fallbackStats) {
      return {
        total_items: fallbackStats.total_items || 0,
        resonance_count: fallbackStats.resonance_count || 0,
        antigravity_count: fallbackStats.antigravity_count || 0,
        muse_count: fallbackStats.muse_count || 0
      };
    }

    return {
      total_items: total,
      resonance_count: resonance,
      antigravity_count: antigravity,
      muse_count: muse
    };
  }

  function deriveSourcesPresent(stats) {
    const arr = [];
    if (stats.antigravity_count > 0 || stats.resonance_count > 0) arr.push('antigravity');
    if (stats.muse_count > 0 || stats.resonance_count > 0) arr.push('muse');
    return arr;
  }

  function getDefaultOriginLabel(origin) {
    if (origin === 'resonance') return '🔥 双源共振';
    if (origin === 'muse') return '🌟 Muse 推荐';
    return '🛰️ 反重力精选';
  }

  /* ------------------------------------------------------------------------
     视图渲染
     ------------------------------------------------------------------------ */
  function renderDateSelector(indexData) {
    const dates = Array.isArray(indexData && indexData.dates) ? indexData.dates : [];
    if (!dates.length) {
      els.dateSelect.innerHTML = '<option value="">暂无归档</option>';
      return;
    }

    els.dateSelect.innerHTML = dates
      .map((entry) => {
        const hasMuse = Array.isArray(entry.sources) && entry.sources.includes('muse');
        const tag = entry.resonance_count > 0
          ? ` · 🔥${entry.resonance_count}`
          : hasMuse
            ? ' · 双源'
            : '';
        return `<option value="${escapeAttr(entry.date)}">${escapeHtml(entry.date)}${escapeHtml(tag)}</option>`;
      })
      .join('');
  }

  function renderAll() {
    if (!state.briefing) return;

    renderNoticeBanner();
    renderSourceStatusPills();
    renderMasthead();
    renderExecutiveBrief();
    renderHighlights();
    renderControlsAndFeed();
    updateFooterProgress();
  }

  function renderNoticeBanner() {
    if (state.isLocalMuseMode) {
      els.noticeBanner.textContent =
        '当前为浏览器本地静态融合预览（未连接本地写入服务），数据已暂存于本机浏览器；可通过「+ 融合 Muse」弹窗随时重置。';
      els.noticeBanner.classList.remove('hidden');
    } else {
      els.noticeBanner.classList.add('hidden');
    }
  }

  function renderSourceStatusPills() {
    const sources = state.briefing.sources_present || [];
    const hasAg = sources.includes('antigravity');
    const hasMuse = sources.includes('muse');

    const pills = [];
    if (hasAg) {
      pills.push('<span class="status-pill status-pill-ag">🛰️ 反重力</span>');
    }
    if (hasMuse) {
      pills.push('<span class="status-pill status-pill-muse">🌟 Muse 已融合</span>');
    } else {
      pills.push(
        '<button type="button" class="status-pill status-pill-pending" data-action="open-muse" title="点击粘贴融合 Muse 简报">+ 待融合 Muse</button>'
      );
    }
    if (state.briefing && state.briefing.ai_refined_by) {
      pills.push(
        `<span class="status-pill status-pill-ag" title="${escapeAttr(state.briefing.ai_refined_by)}">✨ AI 精编</span>`
      );
    }
    if (state.isLocalMuseMode) {
      pills.push('<span class="status-pill status-pill-local">本地预览</span>');
    }

    els.sourceStatusPills.innerHTML = pills.join('');
  }

  function renderMasthead() {
    const b = state.briefing;
    els.mastheadDate.textContent = formatDateHeading(b.date);
    els.mastheadUpdated.textContent = b.generated_at ? `更新于 ${formatTimeLabel(b.generated_at)}` : '';
    els.mastheadTitle.textContent = b.title;
    els.brandEdition.textContent = `${b.date} · 共 ${b.stats.total_items} 条情报`;

    els.statTotal.textContent = String(b.stats.total_items);
    els.statResonance.textContent = String(b.stats.resonance_count);
    els.statAntigravity.textContent = String(b.stats.antigravity_count);
    els.statMuse.textContent = String(b.stats.muse_count);
  }

  function renderExecutiveBrief() {
    if (!els.executiveBriefCard) return;
    const text = (state.briefing && state.briefing.executive_brief || '').trim();
    if (!text) {
      els.executiveBriefCard.classList.add('hidden');
      return;
    }
    els.executiveBriefText.textContent = text;
    if (els.executiveBriefModel) {
      const modelLabel = (state.briefing && state.briefing.ai_refined_by || '').trim();
      els.executiveBriefModel.textContent = modelLabel || 'AI 总编';
      els.executiveBriefModel.classList.toggle('hidden', !modelLabel);
    }
    els.executiveBriefCard.classList.remove('hidden');
  }

  function renderHighlights() {
    const highlights = state.briefing.highlights || [];
    if (!highlights.length) {
      els.highlightsSection.classList.add('hidden');
      return;
    }

    els.highlightsSection.classList.remove('hidden');
    els.highlightsList.innerHTML = highlights
      .map((hl, idx) => {
        const num = String(idx + 1).padStart(2, '0');
        const isRes = (hl.source_tag || '').includes('共振') || (hl.source_tag || '').includes('🔥');
        return `
          <button
            type="button"
            class="highlight-card${isRes ? ' is-resonance' : ''}"
            data-category-id="${escapeAttr(hl.category_id || '')}"
            data-title="${escapeAttr(hl.title || '')}"
          >
            <span class="highlight-index">${num}</span>
            <span class="highlight-body">
              <span class="highlight-meta">
                ${hl.category_label ? `<span class="highlight-cat">${escapeHtml(hl.category_label)}</span>` : ''}
                ${hl.source_tag ? `<span class="highlight-tag">${escapeHtml(hl.source_tag)}</span>` : ''}
              </span>
              <span class="highlight-title">${escapeHtml(hl.title || '')}</span>
              ${hl.reason ? `<span class="highlight-reason">${escapeHtml(hl.reason)}</span>` : ''}
            </span>
          </button>
        `;
      })
      .join('');
  }

  function renderControlsAndFeed() {
    updateSourceFilterBar();
    renderSectionTabs();
    renderFeed();
  }

  function getAllItems() {
    if (!state.briefing) return [];
    return state.briefing.sections.flatMap((s) => s.items);
  }

  function itemMatchesSourceFilter(item, filter) {
    if (filter === 'all') return true;
    if (filter === 'saved') return state.savedIds.has(item.id);
    return item.origin === filter;
  }

  function updateSourceFilterBar() {
    const allItems = getAllItems();
    const counts = {
      all: allItems.length,
      resonance: allItems.filter((i) => i.origin === 'resonance').length,
      antigravity: allItems.filter((i) => i.origin === 'antigravity').length,
      muse: allItems.filter((i) => i.origin === 'muse').length,
      saved: allItems.filter((i) => state.savedIds.has(i.id)).length
    };

    els.sourceFilterBar.querySelectorAll('.filter-pill').forEach((btn) => {
      const key = btn.dataset.source;
      const isActive = key === state.sourceFilter;
      btn.classList.toggle('is-active', isActive);
      btn.setAttribute('aria-selected', String(isActive));
      const countEl = btn.querySelector('[data-count-for]');
      if (countEl && key in counts) {
        countEl.textContent = String(counts[key]);
      }
    });
  }

  function renderSectionTabs() {
    const sections = state.briefing.sections || [];
    const totalMatching = sections.reduce(
      (sum, sec) => sum + sec.items.filter((item) => itemMatchesSourceFilter(item, state.sourceFilter)).length,
      0
    );

    const tabsHtml = [
      `
        <button type="button" class="section-tab${state.sectionFilter === 'all' ? ' is-active' : ''}" data-section="all">
          <span>📋 全部板块</span>
          <span class="section-tab-count">${totalMatching}</span>
        </button>
      `
    ];

    sections.forEach((sec) => {
      const matchCount = sec.items.filter((item) => itemMatchesSourceFilter(item, state.sourceFilter)).length;
      tabsHtml.push(`
        <button type="button" class="section-tab${state.sectionFilter === sec.id ? ' is-active' : ''}" data-section="${escapeAttr(sec.id)}">
          <span>${escapeHtml(sec.emoji)} ${escapeHtml(sec.name)}</span>
          <span class="section-tab-count">${matchCount}</span>
        </button>
      `);
    });

    els.sectionTabs.innerHTML = tabsHtml.join('');
  }

  function renderFeed() {
    const sections = state.briefing.sections || [];
    const visibleSections = [];

    sections.forEach((sec) => {
      if (state.sectionFilter !== 'all' && sec.id !== state.sectionFilter) {
        return;
      }
      const filteredItems = sec.items.filter((item) => itemMatchesSourceFilter(item, state.sourceFilter));
      if (filteredItems.length > 0) {
        visibleSections.push({ section: sec, items: filteredItems });
      }
    });

    if (!visibleSections.length) {
      renderEmptyFilterState();
      return;
    }

    els.feedContainer.innerHTML = visibleSections
      .map(({ section, items }) => {
        const cardsHtml = items
          .map((item) =>
            section.kind === 'github' ? renderGithubCard(item) : renderNewsCard(item)
          )
          .join('');

        return `
          <section class="briefing-section" id="section-${escapeAttr(section.id)}" data-section-id="${escapeAttr(section.id)}">
            <div class="briefing-section-header">
              <h3 class="briefing-section-title">
                <span aria-hidden="true">${escapeHtml(section.emoji)}</span>
                <span>${escapeHtml(section.name)}</span>
              </h3>
              <span class="briefing-section-count">${items.length} 条</span>
            </div>
            <div class="cards-stack">
              ${cardsHtml}
            </div>
          </section>
        `;
      })
      .join('');
  }

  function renderNewsCard(item) {
    const isRes = item.origin === 'resonance';
    const isRead = state.readIds.has(item.id);
    const isSaved = state.savedIds.has(item.id);
    const badgeClass =
      item.origin === 'resonance'
        ? 'origin-badge-resonance'
        : item.origin === 'muse'
          ? 'origin-badge-muse'
          : 'origin-badge-antigravity';

    const safeUrl = sanitizeUrl(item.url);
    const sourceDisplay = item.source_name || (safeUrl ? extractDomain(safeUrl) : '编辑部整理');

    return `
      <article
        class="news-card${isRes ? ' is-resonance' : ''}${isRead ? ' is-read' : ''}"
        data-item-id="${escapeAttr(item.id)}"
        data-item-title="${escapeAttr(item.title)}"
      >
        <div class="card-top-row">
          <span class="origin-badge ${badgeClass}">${escapeHtml(item.origin_label || getDefaultOriginLabel(item.origin))}</span>
          ${isRead ? '<span class="read-indicator">✓ 已读</span>' : ''}
        </div>

        <h4 class="card-title">${escapeHtml(item.title)}</h4>
        ${item.summary ? `<p class="card-summary">${escapeHtml(item.summary)}</p>` : ''}

        ${
          item.why_matters
            ? `
          <div class="callout-box callout-why">
            <span class="callout-label">💡 为什么值得关注</span>
            <p class="callout-text">${escapeHtml(item.why_matters)}</p>
          </div>
        `
            : ''
        }

        ${
          item.muse_note
            ? `
          <div class="callout-box callout-muse">
            <span class="callout-label">🌟 Muse 补充视角</span>
            <p class="callout-text">${escapeHtml(item.muse_note)}</p>
          </div>
        `
            : ''
        }

        <div class="card-footer">
          <div class="source-meta">
            <span>出处：</span>
            ${
              safeUrl
                ? `<a class="source-link" href="${escapeAttr(safeUrl)}" target="_blank" rel="noopener noreferrer" data-mark-read-id="${escapeAttr(item.id)}">${escapeHtml(sourceDisplay)} <span aria-hidden="true">↗</span></a>`
                : `<span>${escapeHtml(sourceDisplay)}</span>`
            }
          </div>

          <div class="card-actions">
            <button
              type="button"
              class="action-chip${isRead ? ' is-active-read' : ''}"
              data-action="toggle-read"
              data-item-id="${escapeAttr(item.id)}"
              aria-pressed="${String(isRead)}"
            >
              ${isRead ? '✓ 已读' : '标为已读'}
            </button>
            <button
              type="button"
              class="action-chip${isSaved ? ' is-active-save' : ''}"
              data-action="toggle-save"
              data-item-id="${escapeAttr(item.id)}"
              aria-pressed="${String(isSaved)}"
            >
              ${isSaved ? '★ 已收藏' : '☆ 收藏'}
            </button>
          </div>
        </div>
      </article>
    `;
  }

  function renderGithubCard(item) {
    const isRes = item.origin === 'resonance';
    const isRead = state.readIds.has(item.id);
    const isSaved = state.savedIds.has(item.id);
    const rankNum = Number(item.rank);
    const rankLabel = Number.isFinite(rankNum) && rankNum > 0 ? `#${rankNum}` : '#';
    const rankClass =
      rankNum === 1 ? ' is-first' : rankNum > 1 && rankNum <= 3 ? ' is-top' : '';

    const repoName = item.repo || item.title;
    const showSubtitle = item.title && item.repo && item.title.trim() !== item.repo.trim();
    const safeUrl = sanitizeUrl(item.url) || (item.repo ? `https://github.com/${encodeURI(item.repo)}` : '');
    const badgeClass =
      item.origin === 'resonance'
        ? 'origin-badge-resonance'
        : item.origin === 'muse'
          ? 'origin-badge-muse'
          : 'origin-badge-antigravity';

    return `
      <article
        class="github-card${isRes ? ' is-resonance' : ''}${isRead ? ' is-read' : ''}"
        data-item-id="${escapeAttr(item.id)}"
        data-item-title="${escapeAttr(item.title)}"
      >
        <div class="github-header">
          <div class="github-identity">
            <span class="rank-badge${rankClass}">${escapeHtml(rankLabel)}</span>
            <div class="github-repo-block">
              ${
                safeUrl
                  ? `<a class="github-repo-name" href="${escapeAttr(safeUrl)}" target="_blank" rel="noopener noreferrer" data-mark-read-id="${escapeAttr(item.id)}">${escapeHtml(repoName)}</a>`
                  : `<span class="github-repo-name">${escapeHtml(repoName)}</span>`
              }
              <div class="github-badges-row">
                ${item.badge ? `<span class="repo-tag-badge">${escapeHtml(item.badge)}</span>` : ''}
                <span class="origin-badge ${badgeClass}">${escapeHtml(item.origin_label || getDefaultOriginLabel(item.origin))}</span>
              </div>
            </div>
          </div>
        </div>

        ${showSubtitle ? `<h4 class="github-subtitle">${escapeHtml(item.title)}</h4>` : ''}
        ${item.summary ? `<p class="github-summary">${escapeHtml(item.summary)}</p>` : ''}

        ${
          item.why_matters
            ? `
          <div class="callout-box callout-why">
            <span class="callout-label">💡 为什么值得关注</span>
            <p class="callout-text">${escapeHtml(item.why_matters)}</p>
          </div>
        `
            : ''
        }

        ${
          item.muse_note
            ? `
          <div class="callout-box callout-muse">
            <span class="callout-label">🌟 Muse 补充视角</span>
            <p class="callout-text">${escapeHtml(item.muse_note)}</p>
          </div>
        `
            : ''
        }

        <div class="card-footer">
          <div class="card-actions">
            <button
              type="button"
              class="action-chip${isRead ? ' is-active-read' : ''}"
              data-action="toggle-read"
              data-item-id="${escapeAttr(item.id)}"
              aria-pressed="${String(isRead)}"
            >
              ${isRead ? '✓ 已读' : '标为已读'}
            </button>
            <button
              type="button"
              class="action-chip${isSaved ? ' is-active-save' : ''}"
              data-action="toggle-save"
              data-item-id="${escapeAttr(item.id)}"
              aria-pressed="${String(isSaved)}"
            >
              ${isSaved ? '★ 已收藏' : '☆ 收藏'}
            </button>
          </div>

          ${
            safeUrl
              ? `<a class="github-cta-btn" href="${escapeAttr(safeUrl)}" target="_blank" rel="noopener noreferrer" data-mark-read-id="${escapeAttr(item.id)}">直达 GitHub <span aria-hidden="true">↗</span></a>`
              : ''
          }
        </div>
      </article>
    `;
  }

  function renderEmptyFilterState() {
    const hasMuse = state.briefing && (state.briefing.sources_present || []).includes('muse');
    let icon = '📭';
    let title = '当前筛选条件下暂无条目';
    let desc = '可以切换其他来源或板块继续阅读。';
    let showMuseBtn = false;

    if (state.sourceFilter === 'saved') {
      icon = '⭐';
      title = '今日还没有收藏条目';
      desc = '阅读时点击卡片底部的「☆ 收藏」，即可将高价值情报集中在此回看。';
    } else if ((state.sourceFilter === 'muse' || state.sourceFilter === 'resonance') && !hasMuse) {
      icon = '🌟';
      title = '今日尚未融合 Muse 推荐';
      desc = '点击下方按钮粘贴 Muse 今日推荐文本，系统将自动识别双源共振与独家补充。';
      showMuseBtn = true;
    }

    els.feedContainer.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon" aria-hidden="true">${icon}</div>
        <h4 class="empty-title">${escapeHtml(title)}</h4>
        <p class="empty-desc">${escapeHtml(desc)}</p>
        <div class="empty-actions">
          <button type="button" class="secondary-btn" data-action="reset-filters">查看全部情报</button>
          ${showMuseBtn ? '<button type="button" class="primary-btn primary-btn-lg" data-action="open-muse">+ 立即融合 Muse</button>' : ''}
        </div>
      </div>
    `;
  }

  function renderErrorState(title, desc) {
    els.mastheadTitle.textContent = title;
    els.highlightsSection.classList.add('hidden');
    els.feedContainer.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon" aria-hidden="true">⚠️</div>
        <h4 class="empty-title">${escapeHtml(title)}</h4>
        <p class="empty-desc">${escapeHtml(desc)}</p>
      </div>
    `;
  }

  function showSkeleton() {
    els.feedContainer.innerHTML = `
      <div class="skeleton-stack" aria-hidden="true">
        <div class="skeleton-card"></div>
        <div class="skeleton-card"></div>
        <div class="skeleton-card"></div>
      </div>
    `;
  }

  function updateFooterProgress() {
    const allItems = getAllItems();
    if (!allItems.length) {
      els.footerProgress.textContent = '';
      return;
    }
    const readCount = allItems.filter((item) => state.readIds.has(item.id)).length;
    const savedCount = allItems.filter((item) => state.savedIds.has(item.id)).length;
    els.footerProgress.textContent = `今日进度：已读 ${readCount}/${allItems.length} · 已收藏 ${savedCount}`;
  }

  /* ------------------------------------------------------------------------
     筛选、跳转与已读/收藏操作
     ------------------------------------------------------------------------ */
  function setSourceFilter(source) {
    state.sourceFilter = source;
    renderControlsAndFeed();
  }

  function setSectionFilter(sectionId) {
    state.sectionFilter = sectionId;
    renderSectionTabs();
    renderFeed();
  }

  function jumpToHighlight(categoryId, titleText) {
    if (!state.briefing) return;

    // 确保导读对应的条目可见
    const targetSection = state.briefing.sections.find((s) => s.id === categoryId);
    if (targetSection) {
      const hasVisible = targetSection.items.some((item) => itemMatchesSourceFilter(item, state.sourceFilter));
      if (!hasVisible) {
        state.sourceFilter = 'all';
      }
      state.sectionFilter = categoryId;
      renderControlsAndFeed();
    } else {
      state.sourceFilter = 'all';
      state.sectionFilter = 'all';
      renderControlsAndFeed();
    }

    // 滚动到对应卡片或板块并脉冲高亮
    requestAnimationFrame(() => {
      const activeTab = els.sectionTabs.querySelector(`.section-tab[data-section="${CSS.escape(state.sectionFilter)}"]`);
      if (activeTab) {
        activeTab.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
      }

      let targetEl = null;
      if (titleText) {
        const cards = Array.from(els.feedContainer.querySelectorAll('[data-item-title]'));
        targetEl = cards.find((el) => {
          const t = el.dataset.itemTitle || '';
          return t === titleText || t.includes(titleText) || titleText.includes(t);
        });
      }
      if (!targetEl && categoryId) {
        targetEl = document.getElementById(`section-${categoryId}`);
      }

      if (targetEl) {
        targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        targetEl.classList.remove('is-flash');
        void targetEl.offsetWidth;
        targetEl.classList.add('is-flash');
      }
    });
  }

  function toggleRead(itemId) {
    if (state.readIds.has(itemId)) {
      state.readIds.delete(itemId);
    } else {
      state.readIds.add(itemId);
    }
    persistMarks();
    renderFeed();
    updateFooterProgress();
  }

  function toggleSave(itemId) {
    const isNowSaved = !state.savedIds.has(itemId);
    if (isNowSaved) {
      state.savedIds.add(itemId);
      showToast('已加入收藏书签', 'success');
    } else {
      state.savedIds.delete(itemId);
    }
    persistMarks();
    updateSourceFilterBar();
    renderSectionTabs();
    renderFeed();
    updateFooterProgress();
  }

  /* ------------------------------------------------------------------------
     融合 Muse 模态弹窗与双模式（后端 API + 静态端本地降级融合）
     ------------------------------------------------------------------------ */
  function openMuseModal() {
    els.museModalDateBadge.textContent = `目标日期：${state.currentDate || '今日'}`;
    els.museModalBackdrop.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    updateCharCount();
    setTimeout(() => els.museTextInput.focus(), 40);
  }

  function closeMuseModal() {
    if (state.isSubmitting) return;
    els.museModalBackdrop.classList.add('hidden');
    document.body.style.overflow = '';
  }

  function updateCharCount() {
    const len = els.museTextInput.value.trim().length;
    els.museCharCount.textContent = `${len} 字`;
  }

  function setSubmitting(loading) {
    state.isSubmitting = loading;
    els.submitMuseBtn.disabled = loading;
    els.resetMuseBtn.disabled = loading;
    els.submitMuseSpinner.classList.toggle('hidden', !loading);
    els.submitMuseLabel.textContent = loading ? '正在融合…' : '立即融合';
  }

  async function handleMuseSubmit() {
    const pastedText = els.museTextInput.value.trim();
    if (!pastedText) {
      showToast('请先粘贴 Muse 每日推荐文本', 'error');
      els.museTextInput.focus();
      return;
    }

    if (!state.currentDate || !state.briefing) {
      showToast('当前尚未加载早报，请稍后再试', 'error');
      return;
    }

    setSubmitting(true);
    try {
      const apiResult = await postJson('/api/ingest/muse', {
        date: state.currentDate,
        text: pastedText
      });

      if (apiResult && apiResult.ok && apiResult.briefing) {
        clearLocalMuseBriefing(state.currentDate);
        state.briefing = normalizeBriefing(apiResult.briefing);
        state.baseBriefing = state.briefing;
        state.isLocalMuseMode = false;
        els.museTextInput.value = '';
        updateCharCount();
        renderAll();
        refreshIndexSilently();
        setSubmitting(false);
        closeMuseModal();

        const st = apiResult.stats || state.briefing.stats;
        showToast(
          `融合完成：发现 ${st.resonance_count || 0} 条双源共振，新增 ${st.muse_count || 0} 条 Muse 推荐`,
          'success'
        );
        return;
      }

      throw new Error((apiResult && apiResult.error) || '后端返回异常');
    } catch (_apiErr) {
      // 自动降级到纯静态浏览器端轻量去重融合 + localStorage 暂存预览
      try {
        const base = state.baseBriefing || state.briefing;
        const { mergedBriefing, addedMuseCount, resonanceCount } = mergeMuseLocally(base, pastedText);
        saveLocalMuseBriefing(state.currentDate, mergedBriefing);

        state.briefing = normalizeBriefing(mergedBriefing);
        state.isLocalMuseMode = true;
        els.museTextInput.value = '';
        updateCharCount();
        renderAll();
        setSubmitting(false);
        closeMuseModal();

        showToast(
          `已启用本地轻量融合（静态预览）：发现 ${resonanceCount} 条双源共振，新增 ${addedMuseCount} 条 Muse 推荐`,
          'success'
        );
      } catch (localErr) {
        setSubmitting(false);
        showToast(`融合失败：${localErr.message || '无法解析输入内容'}`, 'error');
      }
    }
  }

  async function handleMuseReset() {
    if (!state.currentDate) return;

    setSubmitting(true);
    clearLocalMuseBriefing(state.currentDate);

    try {
      const apiResult = await postJson('/api/clear-muse', { date: state.currentDate });
      if (apiResult && apiResult.ok && apiResult.briefing) {
        state.briefing = normalizeBriefing(apiResult.briefing);
        state.baseBriefing = state.briefing;
        state.isLocalMuseMode = false;
        renderAll();
        refreshIndexSilently();
        setSubmitting(false);
        closeMuseModal();
        showToast('已重置本日 Muse 导入，恢复原始早报', 'success');
        return;
      }
      throw new Error('clear-muse-fallback');
    } catch (_err) {
      // 静态环境降级：直接重新加载原始 JSON
      state.isLocalMuseMode = false;
      setSubmitting(false);
      closeMuseModal();
      await loadBriefingForDate(state.currentDate);
      showToast('已清除本地 Muse 融合预览，恢复原始早报', 'success');
    }
  }

  async function postJson(url, payload) {
    const res = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json'
      },
      body: JSON.stringify(payload)
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return res.json();
  }

  /* ------------------------------------------------------------------------
     纯静态环境浏览器端轻量去重融合引擎（Graceful Fallback）
     ------------------------------------------------------------------------ */
  function readLocalMuseBriefing(date) {
    try {
      const raw = localStorage.getItem(STORAGE_KEYS.LOCAL_MUSE_PREFIX + date);
      return raw ? JSON.parse(raw) : null;
    } catch (_err) {
      return null;
    }
  }

  function saveLocalMuseBriefing(date, briefing) {
    try {
      localStorage.setItem(STORAGE_KEYS.LOCAL_MUSE_PREFIX + date, JSON.stringify(briefing));
    } catch (_err) {
      // 忽略配额异常
    }
  }

  function clearLocalMuseBriefing(date) {
    try {
      localStorage.removeItem(STORAGE_KEYS.LOCAL_MUSE_PREFIX + date);
    } catch (_err) {}
  }

  function mergeMuseLocally(baseBriefing, rawText) {
    const cloned = JSON.parse(JSON.stringify(baseBriefing));
    const parsedItems = parseMuseText(rawText);
    if (!parsedItems.length) {
      throw new Error('未识别出有效推荐条目，请确保每条资讯分段或使用列表符号分隔');
    }

    const existingFlat = [];
    cloned.sections.forEach((sec) => {
      sec.items.forEach((item) => existingFlat.push({ section: sec, item }));
    });

    let addedMuseCount = 0;

    parsedItems.forEach((entry, idx) => {
      const bestMatch = findBestMatchingItem(entry, existingFlat);
      if (bestMatch) {
        bestMatch.item.origin = 'resonance';
        bestMatch.item.origin_label = '🔥 双源共振';
        const noteText = entry.summary && entry.summary !== entry.title
          ? entry.summary
          : `Muse 同日重点推荐：「${entry.title}」`;
        bestMatch.item.muse_note = bestMatch.item.muse_note
          ? `${bestMatch.item.muse_note}；${noteText}`
          : noteText;
        if (!bestMatch.item.url && entry.url) {
          bestMatch.item.url = entry.url;
        }
      } else {
        const targetSection = pickTargetSection(entry, cloned.sections);
        const newItem = {
          id: `local-muse-${Date.now()}-${idx}`,
          title: entry.title,
          summary: entry.summary || entry.title,
          why_matters: '',
          source_name: entry.source_name || 'Muse 每日推荐',
          url: entry.url || '',
          origin: 'muse',
          origin_label: '🌟 Muse 推荐',
          muse_note: ''
        };
        if (targetSection.kind === 'github') {
          const repoMatch = (entry.url || '').match(/github\.com\/([^/\s]+\/[^/\s#?]+)/i);
          newItem.repo = repoMatch ? repoMatch[1] : entry.title;
          newItem.rank = targetSection.items.length + 1;
          newItem.badge = 'Muse 精选';
        }
        targetSection.items.push(newItem);
        existingFlat.push({ section: targetSection, item: newItem });
        addedMuseCount += 1;
      }
    });

    // 每个板块内将双源共振置顶
    cloned.sections.forEach((sec) => {
      if (sec.kind !== 'github') {
        sec.items.sort((a, b) => originRank(a.origin) - originRank(b.origin));
      }
    });

    cloned.stats = computeStats(cloned.sections);
    if (!cloned.sources_present.includes('muse')) {
      cloned.sources_present.push('muse');
    }

    return {
      mergedBriefing: cloned,
      addedMuseCount,
      resonanceCount: cloned.stats.resonance_count
    };
  }

  function originRank(origin) {
    if (origin === 'resonance') return 0;
    if (origin === 'antigravity') return 1;
    return 2;
  }

  function parseMuseText(rawText) {
    const normalized = rawText.replace(/\r\n/g, '\n').trim();
    if (!normalized) return [];

    // 优先按双换行切块；若全为单换行列表则按列表项切分
    let blocks = normalized.split(/\n{2,}/).map((b) => b.trim()).filter(Boolean);
    if (blocks.length === 1 && normalized.includes('\n')) {
      const lines = normalized.split('\n').map((l) => l.trim()).filter(Boolean);
      const listChunks = [];
      lines.forEach((line) => {
        if (/^(?:[-*•·]|\d+[.)、]|[一二三四五六七八九十]+[、.]|#{1,4}\s)/.test(line) || listChunks.length === 0) {
          listChunks.push(line);
        } else {
          listChunks[listChunks.length - 1] += '\n' + line;
        }
      });
      blocks = listChunks;
    }

    const items = [];
    blocks.forEach((block) => {
      // 跳过纯分类标题短行（如 "## AI 前沿"）
      if (/^#{1,4}\s+[^\n]{1,18}$/.test(block) && !block.includes('http')) {
        return;
      }

      const urlMatch = block.match(/https?:\/\/[^\s)）\]>]+/i);
      const url = urlMatch ? urlMatch[0].replace(/[.,;，。；]+$/, '') : '';
      const cleanBlock = block
        .replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, '$1')
        .replace(/https?:\/\/[^\s)）\]>]+/gi, '')
        .replace(/\*\*/g, '')
        .trim();

      const lines = cleanBlock.split('\n').map((l) => l.trim()).filter(Boolean);
      if (!lines.length) return;

      let firstLine = lines[0].replace(/^(?:[-*•·]|\d+[.)、]|#{1,4})\s*/, '').trim();
      let title = firstLine;
      let summary = lines.slice(1).join(' ').trim();

      // 若单行内包含冒号或破折号，拆分标题与摘要
      if (!summary) {
        const splitMatch = firstLine.match(/^(.{6,48}?)[：:—–-]\s*(.{8,})$/);
        if (splitMatch) {
          title = splitMatch[1].trim();
          summary = splitMatch[2].trim();
        }
      }

      if (title.length < 3) return;
      items.push({
        title: title.slice(0, 90),
        summary: summary || title,
        url,
        source_name: url ? extractDomain(url) : 'Muse 推荐'
      });
    });

    return items;
  }

  function findBestMatchingItem(entry, existingFlat) {
    const entryUrl = normalizeUrlKey(entry.url);
    const entryTokens = tokenizeForSimilarity(`${entry.title} ${entry.summary}`);
    let best = null;
    let bestScore = 0;

    existingFlat.forEach((pair) => {
      const targetUrl = normalizeUrlKey(pair.item.url);
      if (entryUrl && targetUrl && entryUrl === targetUrl) {
        best = pair;
        bestScore = 1;
        return;
      }

      const targetTokens = tokenizeForSimilarity(`${pair.item.title} ${pair.item.repo || ''} ${pair.item.summary}`);
      const score = jaccardScore(entryTokens, targetTokens);
      if (score > bestScore) {
        bestScore = score;
        best = pair;
      }
    });

    return bestScore >= 0.24 ? best : null;
  }

  function tokenizeForSimilarity(text) {
    const cleaned = (text || '')
      .toLowerCase()
      .replace(/[^\u4e00-\u9fa5a-z0-9]+/g, ' ')
      .trim();
    const set = new Set();
    // 英文/数字词元
    (cleaned.match(/[a-z0-9]{2,}/g) || []).forEach((w) => set.add(w));
    // 中文二元组
    const zh = cleaned.replace(/[^ \u4e00-\u9fa5]/g, '').replace(/\s+/g, '');
    for (let i = 0; i < zh.length - 1; i++) {
      set.add(zh.slice(i, i + 2));
    }
    return set;
  }

  function jaccardScore(setA, setB) {
    if (!setA.size || !setB.size) return 0;
    let inter = 0;
    setA.forEach((tok) => {
      if (setB.has(tok)) inter += 1;
    });
    const union = setA.size + setB.size - inter;
    return union > 0 ? inter / union : 0;
  }

  function pickTargetSection(entry, sections) {
    if (!sections.length) {
      const fallback = { id: 'muse', emoji: '🌟', name: 'Muse 推荐', kind: 'news', items: [] };
      sections.push(fallback);
      return fallback;
    }

    const hay = `${entry.title} ${entry.summary} ${entry.url}`.toLowerCase();
    if (/github\.com\/[^/\s]+\/[^/\s]+/.test(hay)) {
      const gh = sections.find((s) => s.kind === 'github' || s.id.includes('github'));
      if (gh) return gh;
    }

    const rules = [
      { keywords: ['ai', 'llm', 'gpt', 'claude', 'gemini', '模型', '大模型', '智能体', 'agent', '算力', '芯片', 'nvidia', 'openai', 'anthropic'], matchIds: ['ai', 'tech'] },
      { keywords: ['融资', '财报', '股市', '降息', '美联储', '营收', 'ipo', '估值', '宏观', '经济', '基金', '市场'], matchIds: ['finance', 'business', 'macro'] },
      { keywords: ['开源', 'github', 'sdk', '框架', '编程', '开发者', 'rust', 'python', 'typescript', 'api'], matchIds: ['github', 'dev', 'tech'] },
      { keywords: ['产品', '发布', '上线', '硬件', '手机', '苹果', 'apple', 'tesla', '汽车', '机器人'], matchIds: ['product', 'hardware', 'tech'] }
    ];

    for (const rule of rules) {
      if (rule.keywords.some((kw) => hay.includes(kw))) {
        const found = sections.find((s) =>
          rule.matchIds.some((idPart) => (s.id || '').toLowerCase().includes(idPart))
        );
        if (found) return found;
      }
    }

    return sections.find((s) => s.kind !== 'github') || sections[0];
  }

  /* ------------------------------------------------------------------------
     工具函数
     ------------------------------------------------------------------------ */
  function showToast(message, type = 'success') {
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    els.toastContainer.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(6px)';
      toast.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
      setTimeout(() => toast.remove(), 220);
    }, 3600);
  }

  function formatDateHeading(dateStr) {
    if (!dateStr) return "TODAY'S BRIEFING";
    try {
      const [y, m, d] = dateStr.split('-').map(Number);
      const dt = new Date(y, (m || 1) - 1, d || 1);
      const weekdays = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];
      return `${dateStr} · ${weekdays[dt.getDay()]}`;
    } catch (_err) {
      return dateStr;
    }
  }

  function formatTimeLabel(isoStr) {
    try {
      const dt = new Date(isoStr);
      if (Number.isNaN(dt.getTime())) return isoStr;
      const hh = String(dt.getHours()).padStart(2, '0');
      const mm = String(dt.getMinutes()).padStart(2, '0');
      return `${hh}:${mm}`;
    } catch (_err) {
      return isoStr;
    }
  }

  function sanitizeUrl(url) {
    if (!url || typeof url !== 'string') return '';
    const trimmed = url.trim();
    if (/^https?:\/\//i.test(trimmed)) return trimmed;
    return '';
  }

  function normalizeUrlKey(url) {
    const safe = sanitizeUrl(url);
    if (!safe) return '';
    return safe.replace(/^https?:\/\/(www\.)?/i, '').replace(/\/+$/, '').toLowerCase();
  }

  function extractDomain(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, '');
    } catch (_err) {
      return '阅读原文';
    }
  }

  function escapeHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function escapeAttr(str) {
    return escapeHtml(str);
  }

  // 启动应用
  init();
})();

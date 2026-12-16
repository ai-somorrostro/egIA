(() => {
  const FALLBACK_OUTLETS = [
    { media: "elpais", display_name: "El País" },
    { media: "elmundo", display_name: "El Mundo" },
    { media: "rtve", display_name: "RTVE Noticias" },
    { media: "eldiario", display_name: "elDiario.es" },
    { media: "diario_publico", display_name: "Público" },
    { media: "larazon", display_name: "La Razón" },
    { media: "20minutos", display_name: "20minutos" },
    { media: "antena3", display_name: "Antena 3 Noticias" },
    { media: "telecinco", display_name: "Informativos Telecinco" },
    { media: "lacuatro", display_name: "Noticias Cuatro" },
    { media: "elcorreo", display_name: "El Correo" },
    { media: "eitb", display_name: "EITB / Orain" },
    { media: "g24", display_name: "G24 (TVG)" },
    { media: "okdiario", display_name: "OKDIARIO" },
  ];

  const TOPIC_LABELS = {
    politica_nacional: "Política nacional",
    economia: "Economía",
    sociedad: "Sociedad",
    internacional: "Internacional",
    ciencia_tecnologia: "Ciencia y tecnología",
    opinion: "Opinión",
    actualidad: "Actualidad",
  };

  const mainContent = document.getElementById("main-content");
  const navButtons = Array.from(document.querySelectorAll(".nav-btn[data-view]"));
  const viewSections = {
    query: document.getElementById("view-query"),
    daily: document.getElementById("view-daily"),
    search: document.getElementById("view-search"),
    media: document.getElementById("view-media"),
  };

  // Query view elements
  const form = document.getElementById("query-form");
  const questionInput = document.getElementById("question-input");
  const charCounter = document.getElementById("composer-hint");
  const submitBtn = document.getElementById("submit-btn");

  const settingsToggle = document.getElementById("settings-toggle");
  const filtersToggle = document.getElementById("filters-toggle");
  const settingsPanel = document.getElementById("settings-panel");
  const filtersPanel = document.getElementById("filters-panel");
  const settingsSummaryPill = document.getElementById("settings-summary-pill");
  const filtersCountPill = document.getElementById("filters-count-pill");

  const similarityRange = document.getElementById("similarity-range");
  const similarityOutput = document.getElementById("similarity-output");
  const topArticlesInput = document.getElementById("top-articles");
  const includeFactCheckInput = document.getElementById("include-fact-check");
  const includeTraceToggle = document.getElementById("include-trace-toggle");

  const topicSelect = document.getElementById("topic-select");
  const dateFromInput = document.getElementById("date-from");
  const dateToInput = document.getElementById("date-to");
  const mediaCheckboxes = document.getElementById("media-checkboxes");
  const clearFiltersBtn = document.getElementById("clear-filters-btn");

  const statusBanner = document.getElementById("status-banner");
  const resultsSection = document.getElementById("results-section");

  const veracityBlock = document.getElementById("veracity-block");
  const verdictHeadline = document.getElementById("verdict-headline");
  const verdictBadge = document.getElementById("overall-verdict-badge");
  const alignmentBox = document.getElementById("alignment-box");
  const truthValue = document.getElementById("truth-percentage-value");
  const veracityComparison = document.getElementById("veracity-comparison");
  const truthProgressbar = document.getElementById("truth-progressbar");
  const truthProgressFill = document.getElementById("truth-progress-fill");
  const timingsMeta = document.getElementById("timings-meta");

  const toolBadge = document.getElementById("tool-badge");
  const realityPreviewText = document.getElementById("reality-preview-text");
  const factCheckDetails = document.getElementById("fact-check-details");
  const factCheckSummaryBtn = document.getElementById("fact-check-summary-btn");
  const realitySummaryText = document.getElementById("reality-summary-text");
  const factCheckLinksList = document.getElementById("fact-check-links-list");

  const synthesisModeBadge = document.getElementById("synthesis-mode-badge");
  const consensusText = document.getElementById("consensus-text");
  const mediaOutletsList = document.getElementById("media-outlets-list");
  const explainabilityDetails = document.getElementById("explainability-details");
  const explainKpis = document.getElementById("explain-kpis");
  const explainMetricNote = document.getElementById("explain-metric-note");
  const explainClaimsWrap = document.getElementById("explain-claims-wrap");
  const explainClaimsList = document.getElementById("explain-claims-list");
  const explainLimitationsList = document.getElementById("explain-limitations-list");
  const traceSummaryBox = document.getElementById("trace-summary-box");
  const tracePromptPreview = document.getElementById("trace-prompt-preview");

  const rankingSection = document.getElementById("ranking-section");
  const rankingTableBody = document.getElementById("ranking-table-body");

  const sourcesCountBadge = document.getElementById("sources-count-badge");
  const sourcesList = document.getElementById("sources-list");

  // Daily view elements
  const dailyForm = document.getElementById("daily-form");
  const dailyDateInput = document.getElementById("daily-date");
  const dailyMediaSelect = document.getElementById("daily-media");
  const dailyTopicSelect = document.getElementById("daily-topic");
  const dailyLimitInput = document.getElementById("daily-limit");
  const dailyRefreshBtn = document.getElementById("daily-refresh-btn");
  const dailyStatus = document.getElementById("daily-status");
  const dailyResults = document.getElementById("daily-results");

  // Lexical search view elements
  const lexicalSearchForm = document.getElementById("lexical-search-form");
  const lexicalQInput = document.getElementById("lexical-q");
  const lexicalMediaSelect = document.getElementById("lexical-media");
  const lexicalTopicSelect = document.getElementById("lexical-topic");
  const lexicalLimitInput = document.getElementById("lexical-limit");
  const lexicalSubmitBtn = document.getElementById("lexical-submit-btn");
  const searchStatus = document.getElementById("search-status");
  const searchResults = document.getElementById("search-results");

  // Media stats view elements
  const mediaRefreshBtn = document.getElementById("media-refresh-btn");
  const mediaSummaryKpis = document.getElementById("media-summary-kpis");
  const mediaStatus = document.getElementById("media-status");
  const mediaTableWrap = document.getElementById("media-table-wrap");
  const mediaStatsTbody = document.getElementById("media-stats-tbody");

  // Article detail modal elements
  const articleModal = document.getElementById("article-modal");
  const modalCloseBtn = document.getElementById("modal-close-btn");
  const modalLoading = document.getElementById("modal-loading");
  const modalError = document.getElementById("modal-error");
  const modalContent = document.getElementById("modal-content");
  const modalArticleMedia = document.getElementById("modal-article-media");
  const modalArticleTopic = document.getElementById("modal-article-topic");
  const modalArticleSection = document.getElementById("modal-article-section");
  const modalArticleTitle = document.getElementById("modal-article-title");
  const modalArticleMeta = document.getElementById("modal-article-meta");
  const modalArticleDescription = document.getElementById("modal-article-description");
  const modalArticleChips = document.getElementById("modal-article-chips");
  const modalArticleFigure = document.getElementById("modal-article-figure");
  const modalArticleImage = document.getElementById("modal-article-image");
  const modalArticleBody = document.getElementById("modal-article-body");
  const modalFactchecksSection = document.getElementById("modal-factchecks-section");
  const modalFactchecksList = document.getElementById("modal-factchecks-list");
  const modalArticleExternalLink = document.getElementById("modal-article-external-link");

  // Muppet reporter
  const muppetStage = document.getElementById("muppet-stage");
  const muppetFrames = {
    closed: document.getElementById("muppet-closed"),
    half: document.getElementById("muppet-half"),
    open: document.getElementById("muppet-open"),
  };

  let activeTypingTimer = null;
  let activeMouthTimer = null;
  let mediaDisplayMap = new Map(
    FALLBACK_OUTLETS.map((o) => [o.media, o.display_name])
  );
  let loadedViews = { daily: false, media: false };
  let lastFocusedTrigger = null;

  const VERDICT_META = {
    true: {
      label: "Verdadero",
      cls: "good",
      headlinePrefix: "Según las verificaciones, esta afirmación es cierta",
    },
    mostly_true: {
      label: "Verdadero",
      cls: "good",
      headlinePrefix: "Según las verificaciones, es mayormente cierto",
    },
    mixed: {
      label: "Engañoso",
      cls: "warn",
      headlinePrefix: "Afirmación mixta o engañosa: requiere contexto",
    },
    mostly_false: {
      label: "Engañoso",
      cls: "warn",
      headlinePrefix: "Cuidado: esta afirmación es engañosa o mayormente falsa",
    },
    false: {
      label: "Falso",
      cls: "bad",
      headlinePrefix: "Esta afirmación es falsa",
    },
    unverified: {
      label: "No verificable",
      cls: "",
      headlinePrefix: "Sin veredicto previo en Google Fact Check",
    },
  };

  const ALIGNMENT_META = {
    muy_cercano: { label: "Muy cercano", cls: "good" },
    cercano: { label: "Cercano", cls: "good" },
    parcial: { label: "Parcial", cls: "warn" },
    alejado: { label: "Alejado", cls: "bad" },
    indeterminado: { label: "Indeterminado", cls: "" },
  };

  function escapeHtml(value) {
    const div = document.createElement("div");
    div.textContent = value == null ? "" : String(value);
    return div.innerHTML;
  }

  function safeHttpUrl(url) {
    if (!url || typeof url !== "string") return "#";
    const trimmed = url.trim();
    if (/^https?:\/\//i.test(trimmed)) return trimmed;
    return "#";
  }

  function formatApiError(body, status) {
    if (!body || typeof body !== "object") {
      return `Error HTTP ${status}`;
    }
    const detail = body.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail) && detail.length > 0) {
      return detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (!item || typeof item !== "object") return String(item);
          const loc = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : "";
          const fieldLabels = {
            question: "Pregunta",
            q: "Búsqueda",
            top_articles: "Máximo de noticias",
            similarity_threshold: "Similitud mínima",
            date_from: "Fecha desde",
            date_to: "Fecha hasta",
          };
          const label = fieldLabels[loc] || loc;
          const msg = item.msg || item.message || JSON.stringify(item);
          return label ? `${label}: ${msg}` : msg;
        })
        .join(" · ");
    }
    if (detail && typeof detail === "object") {
      return detail.message || JSON.stringify(detail);
    }
    return `Error HTTP ${status}`;
  }

  function formatDateEs(raw) {
    if (!raw) return "Fecha no disponible";
    const parsed = new Date(raw);
    if (Number.isNaN(parsed.getTime())) return String(raw).slice(0, 10);
    return parsed.toLocaleDateString("es-ES", {
      day: "numeric",
      month: "short",
      year: "numeric",
    });
  }

  function formatNumberEs(num) {
    if (num == null || Number.isNaN(Number(num))) return "—";
    return Number(num).toLocaleString("es-ES");
  }

  function showBannerIn(el, kind, message, actionButton = null) {
    el.className = `status-banner ${kind}`;
    el.innerHTML = "";
    if (kind === "loading") {
      const spinner = document.createElement("span");
      spinner.className = "spinner-ring";
      spinner.setAttribute("aria-hidden", "true");
      el.appendChild(spinner);
    }
    const textSpan = document.createElement("span");
    textSpan.textContent = message;
    el.appendChild(textSpan);
    if (actionButton) {
      el.appendChild(document.createElement("br"));
      el.appendChild(actionButton);
    }
    el.classList.remove("hidden");
  }

  function hideBanner(el) {
    el.classList.add("hidden");
    el.textContent = "";
  }

  // View switching
  function switchView(viewName) {
    Object.entries(viewSections).forEach(([key, sec]) => {
      if (sec) sec.classList.toggle("hidden", key !== viewName);
    });
    navButtons.forEach((btn) => {
      const active = btn.dataset.view === viewName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });

    if (viewName !== "query") {
      stopMuppetAndTyping({ hideStage: true });
    }

    window.scrollTo({ top: 0, behavior: "auto" });

    if (viewName === "daily" && !loadedViews.daily) {
      loadDailyNews();
    } else if (viewName === "media" && !loadedViews.media) {
      loadMediaStatsView();
    }
  }

  navButtons.forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  // Query composer helpers
  function updateCounter() {
    charCounter.textContent = `${questionInput.value.length} / 1000`;
  }

  function updateThresholdUI() {
    const val = `${similarityRange.value}%`;
    similarityOutput.textContent = val;
    settingsSummaryPill.textContent = val;
  }

  function getSelectedMedia() {
    return Array.from(
      mediaCheckboxes.querySelectorAll('input[type="checkbox"]:checked')
    ).map((el) => el.value);
  }

  function updateActiveFiltersCount() {
    let count = 0;
    if (topicSelect.value) count += 1;
    if (dateFromInput.value) count += 1;
    if (dateToInput.value) count += 1;
    count += getSelectedMedia().length;

    if (count > 0) {
      filtersCountPill.textContent = String(count);
      filtersCountPill.classList.remove("hidden");
    } else {
      filtersCountPill.classList.add("hidden");
    }
  }

  function setPanelOpen(panel, toggleBtn, open) {
    panel.classList.toggle("hidden", !open);
    toggleBtn.setAttribute("aria-expanded", String(open));
  }

  function toggleExclusivePanel(targetPanel, targetBtn) {
    const willOpen = targetPanel.classList.contains("hidden");
    setPanelOpen(settingsPanel, settingsToggle, false);
    setPanelOpen(filtersPanel, filtersToggle, false);
    if (willOpen) {
      setPanelOpen(targetPanel, targetBtn, true);
    }
  }

  function closeAllPanels() {
    setPanelOpen(settingsPanel, settingsToggle, false);
    setPanelOpen(filtersPanel, filtersToggle, false);
  }

  function renderMediaControls(outlets) {
    mediaCheckboxes.innerHTML = "";
    const previousLexicalMedia = lexicalMediaSelect.value;
    const previousDailyMedia = dailyMediaSelect.value;
    lexicalMediaSelect.innerHTML = '<option value="">Todos los medios</option>';
    dailyMediaSelect.innerHTML = '<option value="">Todos los medios</option>';

    outlets.forEach((outlet) => {
      const displayName = outlet.display_name || outlet.media;
      mediaDisplayMap.set(outlet.media, displayName);

      const label = document.createElement("label");
      label.className = "media-check-item";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.name = "media";
      input.value = outlet.media;
      input.addEventListener("change", updateActiveFiltersCount);
      const span = document.createElement("span");
      span.textContent = displayName;
      label.appendChild(input);
      label.appendChild(span);
      mediaCheckboxes.appendChild(label);

      const lexicalOpt = document.createElement("option");
      lexicalOpt.value = outlet.media;
      lexicalOpt.textContent = displayName;
      lexicalMediaSelect.appendChild(lexicalOpt);

      const dailyOpt = document.createElement("option");
      dailyOpt.value = outlet.media;
      dailyOpt.textContent = displayName;
      dailyMediaSelect.appendChild(dailyOpt);
    });

    if (previousLexicalMedia) {
      lexicalMediaSelect.value = previousLexicalMedia;
    }
    if (previousDailyMedia) {
      dailyMediaSelect.value = previousDailyMedia;
    }
  }

  async function fetchMediaCatalogData() {
    const resp = await fetch("/api/v1/news/media");
    const body = await resp.json();
    if (!resp.ok) {
      throw new Error(formatApiError(body, resp.status));
    }
    return Array.isArray(body) ? body : [];
  }

  async function loadMediaCatalog() {
    try {
      const rows = await fetchMediaCatalogData();
      if (rows.length > 0) {
        renderMediaControls(rows);
        return;
      }
    } catch {
      // Fallback to static outlet list when Postgres catalog is unavailable.
    }
    renderMediaControls(FALLBACK_OUTLETS);
  }

  function stripMarkdownToPlain(text, { trim = true } = {}) {
    if (!text) return "";
    const cleaned = String(text)
      .replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/^#{1,6}\s+/gm, "")
      .replace(/^>\s?/gm, "")
      .replace(/^[-*+]\s+/gm, "• ")
      .replace(/\*\*([^*]+)\*\*/g, "$1")
      .replace(/__([^_]+)__/g, "$1")
      .replace(/(^|\s)\*([^*\n]+)\*(?=$|[\s.,;:!?])/g, "$1$2")
      .replace(/(^|\s)_([^_\n]+)_(?=$|[\s.,;:!?])/g, "$1$2")
      .replace(/`([^`\n]+)`/g, "$1")
      .replace(/\*\*/g, "");
    return trim ? cleaned.trim() : cleaned;
  }

  function formatConsensusWithCitations(text) {
    let safe = escapeHtml(text || "");
    safe = safe.replace(
      /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
    );
    safe = safe.replace(/^#{1,6}\s+(.+)$/gm, "<strong>$1</strong>");
    safe = safe.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/__([^_]+)__/g, "<strong>$1</strong>");
    safe = safe.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
    safe = safe.replace(/`([^`\n]+)`/g, "<code>$1</code>");
    safe = safe.replace(/\*\*/g, "");
    return safe.replace(/\[(P\d+)\]/g, (_, cid) => {
      return `<a class="cite-link" href="#source-${cid}" data-cite="${cid}">[${cid}]</a>`;
    });
  }

  function buildPlainVerdictHeadline(fc) {
    const claims = Array.isArray(fc.claims) ? fc.claims : [];
    const firstClaim = claims[0];
    const vMeta = VERDICT_META[fc.overall_verdict] || VERDICT_META.unverified;

    if (!firstClaim) {
      return vMeta.headlinePrefix;
    }

    const claimSnippet =
      firstClaim.text.length > 110
        ? `${firstClaim.text.slice(0, 107).replace(/\s+\S*$/, "")}…`
        : firstClaim.text;

    if (fc.overall_verdict === "false") {
      return `«${claimSnippet}» es falso.`;
    }
    if (fc.overall_verdict === "mostly_false") {
      return `«${claimSnippet}» es mayormente falso o engañoso.`;
    }
    if (fc.overall_verdict === "mixed") {
      return `«${claimSnippet}» es verdad a medias.`;
    }
    if (fc.overall_verdict === "mostly_true") {
      return `«${claimSnippet}» es mayormente cierto.`;
    }
    if (fc.overall_verdict === "true") {
      return `«${claimSnippet}» es verdadero.`;
    }
    return vMeta.headlinePrefix;
  }

  function renderVerdictBlock(data) {
    const fc = data.fact_check || {};
    const vMeta = VERDICT_META[fc.overall_verdict] || VERDICT_META.unverified;

    veracityBlock.className = `dossier-block veracity-block ${
      vMeta.cls ? `verdict-${vMeta.cls}` : ""
    }`.trim();
    verdictHeadline.textContent = buildPlainVerdictHeadline(fc);
    verdictBadge.className = `verdict-tag ${vMeta.cls}`.trim();
    verdictBadge.textContent = vMeta.label;

    const pct =
      typeof fc.consensus_truth_percentage === "number"
        ? fc.consensus_truth_percentage
        : null;

    if (pct !== null && fc.status === "checked") {
      alignmentBox.classList.remove("hidden");
      truthValue.textContent = `${pct.toFixed(1)}%`;
      truthProgressbar.classList.remove("hidden");
      truthProgressbar.setAttribute("aria-valuenow", String(Math.round(pct)));
      const barTone =
        fc.overall_verdict === "false" || fc.overall_verdict === "mostly_false"
          ? ""
          : pct >= 70
          ? "good"
          : pct >= 40
          ? "warn"
          : "bad";
      requestAnimationFrame(() => {
        truthProgressFill.style.width = `${Math.max(0, Math.min(100, pct))}%`;
      });
      truthProgressFill.className = `meter-fill ${barTone}`.trim();
      veracityComparison.innerHTML = formatConsensusWithCitations(
        fc.comparison_explanation ||
          fc.detail ||
          "Comparación completada entre el consenso mediático y Google Fact Check."
      );
    } else {
      alignmentBox.classList.add("hidden");
      truthValue.textContent = "Sin contraste";
      truthProgressbar.classList.add("hidden");
      truthProgressbar.setAttribute("aria-valuenow", "0");
      truthProgressFill.style.width = "0%";
      truthProgressFill.className = "meter-fill";
      veracityComparison.textContent = "";
    }

    const thresholdPct =
      typeof data.similarity_threshold_pct === "number"
        ? data.similarity_threshold_pct
        : Math.round(((1 + (data.similarity_threshold_used ?? 0.4)) / 2) * 100);
    const totalMs = data.timings_ms ? data.timings_ms.total_ms || 0 : 0;
    timingsMeta.textContent = `Umbral aplicado: ${thresholdPct}% · ${data.media_count} medio(s) · ${
      (data.sources || []).length
    } noticia(s) · ${totalMs} ms`;
  }

  function renderFactCheckLinkRow(link) {
    const li = document.createElement("li");
    li.className = "fact-link-row";

    const left = document.createElement("div");
    const a = document.createElement("a");
    a.href = safeHttpUrl(link.url);
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = link.title || link.url;
    left.appendChild(a);

    const meta = document.createElement("div");
    meta.className = "meta-line";
    const bits = [];
    if (link.publisher_name) bits.push(link.publisher_name);
    if (link.review_date) bits.push(formatDateEs(link.review_date));
    meta.textContent = bits.join(" · ");
    left.appendChild(meta);

    const badge = document.createElement("span");
    const vMeta = VERDICT_META[link.verdict] || VERDICT_META.unverified;
    badge.className = `verdict-tag ${vMeta.cls}`.trim();
    badge.textContent = link.textual_rating || vMeta.label;

    li.appendChild(left);
    li.appendChild(badge);
    return li;
  }

  function renderRealityBlock(fc) {
    const links = Array.isArray(fc.fact_check_links) ? fc.fact_check_links : [];
    const ranking = Array.isArray(fc.media_ranking) ? fc.media_ranking : [];

    if (fc.tool_called && fc.tool_query) {
      toolBadge.classList.remove("hidden");
      toolBadge.textContent = `Consulta: «${fc.tool_query}»`;
    } else {
      toolBadge.classList.add("hidden");
    }

    const fullSummary =
      fc.reality_summary ||
      fc.detail ||
      "No existen verificaciones publicadas en Google Fact Check para esta consulta.";

    if (fc.status === "checked") {
      const plainSummary = stripMarkdownToPlain(fullSummary);
      realityPreviewText.textContent =
        plainSummary.length > 180
          ? `${plainSummary.slice(0, 177).replace(/\s+\S*$/, "")}…`
          : plainSummary;
      realitySummaryText.innerHTML = formatConsensusWithCitations(fullSummary);
      factCheckDetails.classList.remove("hidden");
    } else {
      realityPreviewText.textContent =
        "No hay verificaciones registradas en Google Fact Check sobre esta consulta; puedes contrastar el consenso de la prensa a la izquierda y las fuentes abajo.";
      realitySummaryText.textContent = "";
      factCheckDetails.classList.add("hidden");
    }

    factCheckLinksList.innerHTML = "";
    links.forEach((link) => {
      factCheckLinksList.appendChild(renderFactCheckLinkRow(link));
    });

    factCheckDetails.open = false;
    const summaryParts = [];
    if (links.length) summaryParts.push(`${links.length} enlace${links.length === 1 ? "" : "s"}`);
    if (ranking.length) summaryParts.push(`tabla de ${ranking.length} medios`);
    factCheckSummaryBtn.textContent = summaryParts.length
      ? `Ver análisis detallado (${summaryParts.join(" · ")})`
      : "Ver análisis detallado de verificación";
  }

  function setMuppetFrame(state) {
    Object.entries(muppetFrames).forEach(([key, img]) => {
      if (img) img.classList.toggle("active", key === state);
    });
  }

  function stopMuppetAndTyping({ hideStage = false } = {}) {
    if (activeTypingTimer !== null) {
      clearTimeout(activeTypingTimer);
      activeTypingTimer = null;
    }
    if (activeMouthTimer !== null) {
      clearInterval(activeMouthTimer);
      activeMouthTimer = null;
    }
    setMuppetFrame("closed");
    muppetStage.classList.remove("speaking");
    if (hideStage) {
      muppetStage.classList.add("hidden");
    }
  }

  function startConsensusTypewriter(rawText) {
    stopMuppetAndTyping({ hideStage: true });
    const fullText = rawText || "";
    const plainText = stripMarkdownToPlain(fullText);
    const reduceMotion =
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (!plainText || reduceMotion) {
      consensusText.innerHTML = formatConsensusWithCitations(fullText);
      return;
    }

    muppetStage.classList.remove("hidden");
    muppetStage.classList.add("speaking");

    const mouthSequence = ["half", "open", "half", "closed", "open", "half"];
    let mouthStep = 0;
    let charIndex = 0;

    setMuppetFrame("half");
    activeMouthTimer = setInterval(() => {
      mouthStep = (mouthStep + 1) % mouthSequence.length;
      setMuppetFrame(mouthSequence[mouthStep]);
    }, 115);

    const stepSize = Math.max(2, Math.ceil(plainText.length / 150));

    function tick() {
      charIndex = Math.min(plainText.length, charIndex + stepSize);
      const partial = plainText.slice(0, charIndex);
      consensusText.innerHTML = `${escapeHtml(partial)}<span class="typing-cursor" aria-hidden="true"></span>`;

      if (charIndex < plainText.length) {
        const lastChar = partial[partial.length - 1];
        const delay = /[.,;:!?]/.test(lastChar) ? 75 : 22;
        if (/[.,;!?]/.test(lastChar)) {
          setMuppetFrame("closed");
        }
        activeTypingTimer = setTimeout(tick, delay);
      } else {
        stopMuppetAndTyping({ hideStage: false });
        consensusText.innerHTML = formatConsensusWithCitations(fullText);
      }
    }

    tick();
  }

  function renderConsensusBlock(data) {
    synthesisModeBadge.textContent =
      data.synthesis_mode === "abstained" || data.abstained
        ? "Abstención (sin base suficiente)"
        : data.synthesis_mode === "llm"
        ? "Redacción LLM"
        : data.synthesis_mode === "extractive_fallback"
        ? "Resumen extractivo"
        : "Sin resultados";
    startConsensusTypewriter(data.consensus_summary);

    mediaOutletsList.innerHTML = "";
    const outlets = Array.isArray(data.media_outlets) ? data.media_outlets : [];
    outlets.forEach((outlet) => {
      const li = document.createElement("li");
      li.innerHTML = `<strong>${escapeHtml(outlet.media_display_name)}</strong> <span class="outlet-pct">${outlet.max_similarity_pct.toFixed(
        1
      )}% (${outlet.articles_count})</span>`;
      mediaOutletsList.appendChild(li);
    });
  }

  function renderExplainabilityBlock(data) {
    if (!explainabilityDetails) return;
    const exp = data.explainability;
    const trace = data.retrieval_trace;

    if (!exp && !trace) {
      explainabilityDetails.classList.add("hidden");
      return;
    }
    explainabilityDetails.classList.remove("hidden");
    explainabilityDetails.open = Boolean(data.abstained);

    if (exp) {
      explainKpis.innerHTML = `
        <div class="explain-kpi"><span>Respaldo (Groundedness)</span><strong>${Math.round(
          (exp.groundedness_score || 0) * 100
        )}%</strong></div>
        <div class="explain-kpi"><span>Cobertura de citas</span><strong>${Math.round(
          (exp.citation_coverage_ratio || 0) * 100
        )}%</strong></div>
        <div class="explain-kpi"><span>Solapamiento léxico</span><strong>${Math.round(
          (exp.lexical_overlap_ratio || 0) * 100
        )}%</strong></div>
        <div class="explain-kpi"><span>Similitud media / máx.</span><strong>${Number(
          exp.mean_source_similarity_pct || 0
        ).toFixed(1)}% / ${Number(exp.max_source_similarity_pct || 0).toFixed(1)}%</strong></div>
      `;
      explainMetricNote.textContent = exp.relevance_metric_explanation || "";

      explainClaimsList.innerHTML = "";
      const claims = Array.isArray(exp.claim_supports) ? exp.claim_supports : [];
      if (claims.length) {
        explainClaimsWrap.classList.remove("hidden");
        claims.forEach((item) => {
          const li = document.createElement("li");
          li.className = `explain-claim-row ${item.supported ? "supported" : "unsupported"}`;
          const cites = (item.cited_ids || []).length
            ? item.cited_ids.map((id) => `<span class="digest-cite">[${escapeHtml(id)}]</span>`).join(" ")
            : '<span class="meta-pill">Sin cita explícita</span>';
          const scorePct = Math.round((item.support_score || 0) * 100);
          li.innerHTML = `
            <div class="explain-claim-text">${escapeHtml(item.claim_text)}</div>
            <div class="explain-claim-meta">
              <span>${cites}</span>
              <span class="verdict-tag ${item.supported ? "good" : "warn"}">Soporte ${scorePct}%</span>
            </div>
          `;
          explainClaimsList.appendChild(li);
        });
      } else {
        explainClaimsWrap.classList.add("hidden");
      }

      explainLimitationsList.innerHTML = "";
      const limits = Array.isArray(exp.limitations) ? exp.limitations : [];
      if (limits.length) {
        explainLimitationsList.classList.remove("hidden");
        limits.forEach((lim) => {
          const li = document.createElement("li");
          li.textContent = lim;
          explainLimitationsList.appendChild(li);
        });
      } else {
        explainLimitationsList.classList.add("hidden");
      }
    }

    if (trace) {
      traceSummaryBox.classList.remove("hidden");
      const stemsText = (trace.extracted_stems || []).join(", ") || "—";
      const filtersText =
        trace.filters_applied && Object.keys(trace.filters_applied).length
          ? JSON.stringify(trace.filters_applied)
          : "Ninguno";
      traceSummaryBox.innerHTML = `
        <h3 class="subsection-title">Traza de acceso a la base de conocimiento</h3>
        <ol class="trace-steps">
          <li><strong>Embedding:</strong> ${escapeHtml(trace.embedding_model)} (${trace.embedding_dims}d) · stems: <code>${escapeHtml(stemsText)}</code></li>
          <li><strong>Búsqueda kNN (${escapeHtml(trace.es_index)}):</strong> ${trace.es_total_hits} hits → ${trace.hits_above_threshold} ≥ ${Number(trace.similarity_threshold_pct || 70).toFixed(1)}% → ${trace.hits_after_lexical_guard} tras guardia léxica → ${trace.selected_articles_count} seleccionados (filtros: <code>${escapeHtml(filtersText)}</code>)</li>
          <li><strong>Síntesis:</strong> modo <code>${escapeHtml(trace.synthesis_mode)}</code>${trace.abstained ? " · abstención activada" : ""}</li>
        </ol>
      `;
      if (trace.prompt_preview) {
        tracePromptPreview.classList.remove("hidden");
        tracePromptPreview.textContent = trace.prompt_preview;
      } else {
        tracePromptPreview.classList.add("hidden");
        tracePromptPreview.textContent = "";
      }
    } else {
      traceSummaryBox.classList.add("hidden");
      tracePromptPreview.classList.add("hidden");
    }
  }

  function renderRankingTable(fc) {
    const ranking = Array.isArray(fc.media_ranking) ? fc.media_ranking : [];
    rankingTableBody.innerHTML = "";

    if (!ranking.length) {
      rankingSection.classList.add("hidden");
      return;
    }

    rankingSection.classList.remove("hidden");
    ranking.forEach((row, index) => {
      const pct =
        typeof row.alignment_percentage === "number"
          ? row.alignment_percentage
          : Math.round((row.reality_score || 0) * 1000) / 10;
      const aMeta = ALIGNMENT_META[row.alignment_label] || ALIGNMENT_META.indeterminado;
      const linksHtml = (row.article_urls || [])
        .slice(0, 3)
        .map(
          (url, i) =>
            `<a href="${escapeHtml(safeHttpUrl(url))}" target="_blank" rel="noopener noreferrer">Enlace ${
              i + 1
            }</a>`
        )
        .join(" · ");

      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${index + 1}</td>
        <td>
          <strong>${escapeHtml(row.media_display_name)}</strong>
          ${linksHtml ? `<div class="table-links">${linksHtml}</div>` : ""}
        </td>
        <td class="num-col">
          <div class="table-meter">
            <span class="table-meter-track" aria-hidden="true">
              <span class="table-meter-fill" style="width:${Math.max(0, Math.min(100, pct))}%"></span>
            </span>
            <strong>${pct.toFixed(1)}%</strong>
          </div>
        </td>
        <td><span class="verdict-tag ${aMeta.cls}">${aMeta.label}</span></td>
      `;
      rankingTableBody.appendChild(tr);
    });
  }

  function renderSources(sources) {
    sourcesList.innerHTML = "";
    sourcesCountBadge.textContent = `${sources.length} artículo${
      sources.length === 1 ? "" : "s"
    }`;

    sources.forEach((src) => {
      const simPct =
        typeof src.similarity_percentage === "number"
          ? src.similarity_percentage
          : Math.round(((1 + Math.max(-1, Math.min(1, src.score || 0))) / 2) * 1000) / 10;
      const authors =
        src.authors && src.authors.length ? src.authors.join(", ") : "Redacción";
      const dateStr = formatDateEs(src.published_at);
      const rawSnippet = stripMarkdownToPlain(src.snippet || "").replace(/\s+/g, " ").trim();
      const shortSnippet =
        rawSnippet.length > 180
          ? `${rawSnippet.slice(0, 177).replace(/\s+\S*$/, "")}…`
          : rawSnippet;

      const card = document.createElement("article");
      card.className = "news-card";
      card.id = `source-${src.citation_id}`;
      card.innerHTML = `
        <div>
          <div class="news-card-meta">
            <span class="news-outlet-wrap">
              <span class="digest-cite">[${escapeHtml(src.citation_id)}]</span>
              <span class="news-outlet" title="${escapeHtml(src.media_display_name)}">${escapeHtml(
        src.media_display_name
      )}</span>
            </span>
            <span class="news-sim">${simPct.toFixed(1)}%</span>
          </div>
          <h3 class="news-headline">
            <a href="${escapeHtml(safeHttpUrl(src.url))}" target="_blank" rel="noopener noreferrer">
              ${escapeHtml(src.title)}
            </a>
          </h3>
        </div>
        <p class="news-snippet">${escapeHtml(shortSnippet)}</p>
        ${
          Array.isArray(src.matched_terms) && src.matched_terms.length
            ? `<div class="matched-terms-row">${src.matched_terms
                .slice(0, 5)
                .map((t) => `<span class="mini-tag">${escapeHtml(t)}</span>`)
                .join("")}</div>`
            : ""
        }
        <div class="news-card-footer">
          <span>${escapeHtml(authors)} · ${escapeHtml(dateStr)}</span>
          <div class="news-card-actions">
            <button type="button" class="secondary-btn" data-article-id="${escapeHtml(
              src.article_id
            )}">
              Ver ficha
            </button>
            <a class="news-link" href="${escapeHtml(
              safeHttpUrl(src.url)
            )}" target="_blank" rel="noopener noreferrer">
              Medio →
            </a>
          </div>
        </div>
      `;
      sourcesList.appendChild(card);
    });
  }

  async function executeQuery(overrideThreshold = null) {
    const question = questionInput.value.trim();
    if (question.length < 3) {
      showBannerIn(statusBanner, "error", "Escribe una pregunta de al menos 3 caracteres.");
      questionInput.focus();
      return;
    }

    closeAllPanels();

    const thresholdPct =
      overrideThreshold !== null ? overrideThreshold : Number(similarityRange.value);
    if (overrideThreshold !== null) {
      similarityRange.value = String(overrideThreshold);
      updateThresholdUI();
    }

    const rawTopArticles = Number(topArticlesInput.value || 25);
    if (!Number.isFinite(rawTopArticles) || rawTopArticles < 1 || rawTopArticles > 200) {
      showBannerIn(
        statusBanner,
        "error",
        "El máximo de noticias a analizar debe estar entre 1 y 200."
      );
      setPanelOpen(settingsPanel, settingsToggle, true);
      topArticlesInput.focus();
      return;
    }

    const payload = {
      question,
      similarity_threshold: Math.round((2 * (thresholdPct / 100) - 1) * 1000) / 1000,
      top_articles: Math.round(rawTopArticles),
      include_fact_check: includeFactCheckInput.checked,
      include_trace: includeTraceToggle ? includeTraceToggle.checked : true,
    };

    const selectedMedia = getSelectedMedia();
    if (selectedMedia.length) payload.media = selectedMedia;
    if (topicSelect.value) payload.topic = topicSelect.value;
    if (dateFromInput.value) payload.date_from = dateFromInput.value;
    if (dateToInput.value) payload.date_to = dateToInput.value;

    submitBtn.disabled = true;
    stopMuppetAndTyping({ hideStage: true });
    mainContent.classList.add("has-activity");
    resultsSection.classList.add("hidden");
    truthProgressFill.style.width = "0%";
    showBannerIn(
      statusBanner,
      "loading",
      `Buscando noticias (>= ${thresholdPct}%), resumiendo consenso y contrastando con Google Fact Check…`
    );

    try {
      const resp = await fetch("/api/v1/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await resp.json();
      if (!resp.ok) {
        throw new Error(formatApiError(body, resp.status));
      }

      if (!body.found) {
        let retryBtn = null;
        if (thresholdPct > 60) {
          retryBtn = document.createElement("button");
          retryBtn.type = "button";
          retryBtn.className = "retry-btn";
          retryBtn.textContent = "Reintentar con 60% de similitud";
          retryBtn.addEventListener("click", () => executeQuery(60));
        }
        showBannerIn(
          statusBanner,
          "empty",
          `${body.consensus_summary} (ninguna noticia relevante superó el ${thresholdPct}%).`,
          retryBtn
        );
        return;
      }

      hideBanner(statusBanner);
      renderVerdictBlock(body);
      renderRealityBlock(body.fact_check || {});
      renderConsensusBlock(body);
      renderExplainabilityBlock(body);
      renderRankingTable(body.fact_check || {});
      renderSources(body.sources || []);
      resultsSection.classList.remove("hidden");
    } catch (err) {
      showBannerIn(
        statusBanner,
        "error",
        `No se pudo completar la consulta: ${err instanceof Error ? err.message : String(err)}`
      );
    } finally {
      submitBtn.disabled = false;
    }
  }

  function formatLexicalSnippet(rawSnippet) {
    if (!rawSnippet) return "";
    const parts = String(rawSnippet).split(/(<b>[\s\S]*?<\/b>)/gi);
    const htmlParts = parts
      .map((part) => {
        if (!part) return "";
        const boldMatch = part.match(/^<b>([\s\S]*?)<\/b>$/i);
        if (boldMatch) {
          const cleanTerm = stripMarkdownToPlain(
            boldMatch[1].replace(/<[^>]+>/g, " "),
            { trim: false }
          )
            .replace(/\s+/g, " ")
            .trim();
          if (!cleanTerm) return "";
          return `<mark class="search-hit">${escapeHtml(cleanTerm)}</mark>`;
        }
        const cleanText = stripMarkdownToPlain(
          part.replace(/<[^>]+>/g, " "),
          { trim: false }
        ).replace(/\s+/g, " ");
        return escapeHtml(cleanText);
      })
      .filter(Boolean);
    return htmlParts.join("").trim();
  }

  // Daily News view (GET /api/v1/news/daily)
  function renderNewsArticleCard(
    item,
    { snippet = null, badgeText = null, badgeTitle = "" } = {}
  ) {
    const mediaName = mediaDisplayMap.get(item.media) || item.media;
    const topicLabel = TOPIC_LABELS[item.topic] || item.topic || "";
    const dateLabel = formatDateEs(item.published_at_utc || item.published_date);
    const snippetHtml = snippet ? formatLexicalSnippet(snippet) : "";

    const card = document.createElement("article");
    card.className = "news-card";
    card.innerHTML = `
      <div>
        <div class="news-card-meta">
          <span class="news-outlet" title="${escapeHtml(mediaName)}">${escapeHtml(mediaName)}</span>
          ${
            badgeText
              ? `<span class="news-sim"${
                  badgeTitle ? ` title="${escapeHtml(badgeTitle)}"` : ""
                }>${escapeHtml(badgeText)}</span>`
              : topicLabel
              ? `<span class="topic-pill">${escapeHtml(topicLabel)}</span>`
              : ""
          }
        </div>
        <h3 class="news-headline">
          <a href="${escapeHtml(safeHttpUrl(item.url))}" target="_blank" rel="noopener noreferrer">
            ${escapeHtml(item.title)}
          </a>
        </h3>
      </div>
      ${
        snippetHtml
          ? `<p class="news-snippet">${snippetHtml}</p>`
          : ""
      }
      <div class="news-card-footer">
        <span>${escapeHtml(dateLabel)} · ${formatNumberEs(item.word_count)} palabras</span>
        <div class="news-card-actions">
          <button type="button" class="secondary-btn" data-article-id="${escapeHtml(
            item.article_id
          )}">
            Ver ficha
          </button>
          <a class="news-link" href="${escapeHtml(
            safeHttpUrl(item.url)
          )}" target="_blank" rel="noopener noreferrer">
            Leer →
          </a>
        </div>
      </div>
    `;
    return card;
  }

  async function loadDailyNews() {
    loadedViews.daily = true;
    dailyRefreshBtn.disabled = true;
    dailyResults.innerHTML = "";
    showBannerIn(dailyStatus, "loading", "Cargando noticias del día desde PostgreSQL…");

    const selectedMedia = dailyMediaSelect.value;
    const selectedTopic = dailyTopicSelect.value;
    const rawLimit = Number(dailyLimitInput.value || 30);
    const effectiveLimit =
      Number.isFinite(rawLimit) && rawLimit >= 1 && rawLimit <= 200
        ? Math.round(rawLimit)
        : 30;

    const params = new URLSearchParams();
    if (dailyDateInput.value) params.set("target_date", dailyDateInput.value);
    if (selectedMedia) params.set("media", selectedMedia);
    if (selectedTopic) params.set("topic", selectedTopic);
    params.set("limit", String(effectiveLimit));

    try {
      const resp = await fetch(`/api/v1/news/daily?${params.toString()}`);
      const body = await resp.json();
      if (!resp.ok) {
        throw new Error(formatApiError(body, resp.status));
      }
      let rows = Array.isArray(body) ? body : [];
      const backendIgnoredFilter =
        (selectedMedia && rows.some((r) => r.media !== selectedMedia)) ||
        (selectedTopic && rows.some((r) => r.topic !== selectedTopic));
      if (backendIgnoredFilter && effectiveLimit < 200) {
        const fallbackParams = new URLSearchParams(params);
        fallbackParams.set("limit", "200");
        const fallbackResp = await fetch(
          `/api/v1/news/daily?${fallbackParams.toString()}`
        );
        if (fallbackResp.ok) {
          const fallbackBody = await fallbackResp.json();
          if (Array.isArray(fallbackBody)) rows = fallbackBody;
        }
      }
      const filteredRows = rows
        .filter((r) => {
          if (selectedMedia && r.media !== selectedMedia) return false;
          if (selectedTopic && r.topic !== selectedTopic) return false;
          return true;
        })
        .slice(0, effectiveLimit);

      if (filteredRows.length === 0) {
        showBannerIn(
          dailyStatus,
          "empty",
          "No se encontraron noticias para los filtros seleccionados."
        );
        return;
      }
      hideBanner(dailyStatus);
      filteredRows.forEach((item) => {
        dailyResults.appendChild(renderNewsArticleCard(item));
      });
    } catch (err) {
      showBannerIn(
        dailyStatus,
        "error",
        `No se pudieron cargar las noticias diarias: ${
          err instanceof Error ? err.message : String(err)
        }`
      );
    } finally {
      dailyRefreshBtn.disabled = false;
    }
  }

  // Lexical Search view (GET /api/v1/news/search?q=...)
  async function runLexicalSearch() {
    const q = lexicalQInput.value.trim();
    if (q.length < 2) {
      showBannerIn(searchStatus, "error", "Introduce al menos 2 caracteres para buscar.");
      lexicalQInput.focus();
      return;
    }

    lexicalSubmitBtn.disabled = true;
    searchResults.innerHTML = "";
    showBannerIn(searchStatus, "loading", `Buscando «${q}» en PostgreSQL…`);

    const params = new URLSearchParams({ q });
    if (lexicalMediaSelect.value) params.set("media", lexicalMediaSelect.value);
    if (lexicalTopicSelect.value) params.set("topic", lexicalTopicSelect.value);
    const limitVal = Number(lexicalLimitInput.value || 15);
    if (Number.isFinite(limitVal) && limitVal >= 1 && limitVal <= 50) {
      params.set("limit", String(Math.round(limitVal)));
    }

    try {
      const resp = await fetch(`/api/v1/news/search?${params.toString()}`);
      const body = await resp.json();
      if (!resp.ok) {
        throw new Error(formatApiError(body, resp.status));
      }
      if (!Array.isArray(body) || body.length === 0) {
        showBannerIn(
          searchStatus,
          "empty",
          `No hubo coincidencias léxicas para «${q}» en PostgreSQL.`
        );
        return;
      }
      hideBanner(searchStatus);
      body.forEach((item) => {
        const rankLabel =
          typeof item.rank === "number"
            ? `Relevancia ${item.rank.toFixed(2)}`
            : null;
        searchResults.appendChild(
          renderNewsArticleCard(item, {
            snippet: item.snippet,
            badgeText: rankLabel,
            badgeTitle:
              "Puntuación de relevancia léxica en PostgreSQL (ts_rank_cd)",
          })
        );
      });
    } catch (err) {
      showBannerIn(
        searchStatus,
        "error",
        `Error en la búsqueda léxica: ${err instanceof Error ? err.message : String(err)}`
      );
    } finally {
      lexicalSubmitBtn.disabled = false;
    }
  }

  // Media Stats view (GET /api/v1/news/media)
  async function loadMediaStatsView() {
    loadedViews.media = true;
    mediaRefreshBtn.disabled = true;
    mediaSummaryKpis.classList.add("hidden");
    mediaTableWrap.classList.add("hidden");
    mediaStatsTbody.innerHTML = "";
    showBannerIn(mediaStatus, "loading", "Consultando estadísticas por medio en PostgreSQL…");

    try {
      const rows = await fetchMediaCatalogData();
      if (!rows.length) {
        showBannerIn(mediaStatus, "empty", "No hay medios registrados en PostgreSQL.");
        return;
      }

      renderMediaControls(rows);
      hideBanner(mediaStatus);

      const totalArticles = rows.reduce((acc, r) => acc + (Number(r.articles) || 0), 0);
      const totalWords = rows.reduce((acc, r) => acc + (Number(r.total_words) || 0), 0);
      const avgWordsOverall = totalArticles > 0 ? Math.round(totalWords / totalArticles) : 0;

      mediaSummaryKpis.innerHTML = `
        <div class="kpi-card">
          <div class="kpi-label">Medios activos</div>
          <div class="kpi-value">${formatNumberEs(rows.length)}</div>
        </div>
        <div class="kpi-card accent-tropical">
          <div class="kpi-label">Artículos indexados</div>
          <div class="kpi-value">${formatNumberEs(totalArticles)}</div>
        </div>
        <div class="kpi-card accent-saffron">
          <div class="kpi-label">Palabras totales</div>
          <div class="kpi-value">${formatNumberEs(totalWords)}</div>
        </div>
        <div class="kpi-card accent-slate">
          <div class="kpi-label">Media palabras / artículo</div>
          <div class="kpi-value">${formatNumberEs(avgWordsOverall)}</div>
        </div>
      `;
      mediaSummaryKpis.classList.remove("hidden");

      rows.forEach((row) => {
        const tr = document.createElement("tr");
        const range =
          row.oldest_date || row.newest_date
            ? `${formatDateEs(row.oldest_date)} — ${formatDateEs(row.newest_date)}`
            : "Sin fechas";
        tr.innerHTML = `
          <td>
            <div class="media-outlet-cell">
              <strong>${escapeHtml(row.display_name || row.media)}</strong>
            </div>
          </td>
          <td class="num-col"><strong>${formatNumberEs(row.articles)}</strong></td>
          <td class="num-col">${formatNumberEs(row.total_words)}</td>
          <td class="num-col">${
            row.avg_words != null ? formatNumberEs(Math.round(Number(row.avg_words))) : "—"
          }</td>
          <td class="date-range-col">${escapeHtml(range)}</td>
          <td class="actions-col">
            <button
              type="button"
              class="secondary-btn icon-action-btn"
              data-filter-media="${escapeHtml(row.media)}"
              aria-label="Buscar noticias en ${escapeHtml(row.display_name || row.media)}"
              title="Buscar en ${escapeHtml(row.display_name || row.media)}"
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2.2"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <circle cx="11" cy="11" r="8"></circle>
                <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
              </svg>
            </button>
          </td>
        `;
        mediaStatsTbody.appendChild(tr);
      });
      mediaTableWrap.classList.remove("hidden");
    } catch (err) {
      showBannerIn(
        mediaStatus,
        "error",
        `No se pudo cargar el catálogo de medios: ${
          err instanceof Error ? err.message : String(err)
        }`
      );
    } finally {
      mediaRefreshBtn.disabled = false;
    }
  }

  // Article detail modal (GET /api/v1/news/articles/{article_id})
  function closeArticleModal() {
    if (typeof articleModal.close === "function" && articleModal.open) {
      articleModal.close();
    } else {
      articleModal.removeAttribute("open");
    }
    if (lastFocusedTrigger && typeof lastFocusedTrigger.focus === "function") {
      lastFocusedTrigger.focus();
      lastFocusedTrigger = null;
    }
  }

  async function openArticleModal(articleId, triggerEl = null) {
    if (!articleId) return;
    lastFocusedTrigger = triggerEl;

    modalContent.classList.add("hidden");
    modalError.classList.add("hidden");
    modalLoading.classList.remove("hidden");
    modalArticleMedia.textContent = "Cargando…";
    modalArticleTopic.textContent = "";
    modalArticleSection.classList.add("hidden");

    if (typeof articleModal.showModal === "function") {
      if (!articleModal.open) articleModal.showModal();
    } else {
      articleModal.setAttribute("open", "true");
    }

    try {
      const resp = await fetch(`/api/v1/news/articles/${encodeURIComponent(articleId)}`);
      const body = await resp.json();
      if (!resp.ok) {
        throw new Error(formatApiError(body, resp.status));
      }

      modalArticleMedia.textContent = body.media_display_name || body.media;
      modalArticleTopic.textContent = body.topic_display_name || body.topic || "Actualidad";
      if (body.section) {
        modalArticleSection.textContent = body.section;
        modalArticleSection.classList.remove("hidden");
      } else {
        modalArticleSection.classList.add("hidden");
      }

      modalArticleTitle.textContent = body.title || "Sin título";
      modalArticleMeta.textContent = `${formatDateEs(
        body.published_at_utc || body.published_date
      )} · ${formatNumberEs(body.word_count)} palabras · Idioma: ${body.language || "es"}`;

      if (body.description) {
        modalArticleDescription.textContent = body.description;
        modalArticleDescription.classList.remove("hidden");
      } else {
        modalArticleDescription.classList.add("hidden");
      }

      modalArticleChips.innerHTML = "";
      (body.authors || []).forEach((author) => {
        const span = document.createElement("span");
        span.className = "chip chip-author";
        span.textContent = `Autor: ${author}`;
        modalArticleChips.appendChild(span);
      });
      (body.tags || []).forEach((tag) => {
        const span = document.createElement("span");
        span.className = "chip";
        span.textContent = `#${tag}`;
        modalArticleChips.appendChild(span);
      });

      const imgUrl = safeHttpUrl(body.image_url);
      if (imgUrl !== "#") {
        modalArticleImage.src = imgUrl;
        modalArticleImage.alt = body.title || "Imagen del artículo";
        modalArticleFigure.classList.remove("hidden");
      } else {
        modalArticleFigure.classList.add("hidden");
        modalArticleImage.removeAttribute("src");
      }

      modalArticleBody.textContent = body.body || "Sin contenido disponible.";

      modalFactchecksList.innerHTML = "";
      const fcs = Array.isArray(body.fact_checks) ? body.fact_checks : [];
      if (fcs.length === 0) {
        modalFactchecksSection.classList.add("hidden");
      } else {
        modalFactchecksSection.classList.remove("hidden");
        fcs.forEach((fc) => {
          const vMeta = VERDICT_META[fc.verdict] || VERDICT_META.unverified;
          const div = document.createElement("div");
          div.className = "modal-fc-item";
          const evLinks = (fc.evidence_urls || [])
            .map(
              (u, idx) =>
                `<a href="${escapeHtml(safeHttpUrl(u))}" target="_blank" rel="noopener noreferrer">Fuente ${
                  idx + 1
                }</a>`
            )
            .join(" · ");
          div.innerHTML = `
            <div class="block-header-line">
              <strong>${escapeHtml(fc.claim_text)}</strong>
              <span class="verdict-tag ${vMeta.cls}">${escapeHtml(
            fc.verdict || vMeta.label
          )}</span>
            </div>
            ${fc.explanation ? `<p class="prose-note">${escapeHtml(fc.explanation)}</p>` : ""}
            <p class="meta-line">
              ${escapeHtml(fc.source_api || "fact-check")} · ${formatDateEs(fc.checked_at)}
              ${fc.confidence != null ? ` · Confianza: ${(fc.confidence * 100).toFixed(0)}%` : ""}
              ${evLinks ? ` · ${evLinks}` : ""}
            </p>
          `;
          modalFactchecksList.appendChild(div);
        });
      }

      modalArticleExternalLink.href = safeHttpUrl(body.url);

      modalLoading.classList.add("hidden");
      modalContent.classList.remove("hidden");
    } catch (err) {
      modalLoading.classList.add("hidden");
      showBannerIn(
        modalError,
        "error",
        `No se pudo cargar el detalle del artículo: ${
          err instanceof Error ? err.message : String(err)
        }`
      );
    }
  }

  // Event delegation for "Ver ficha" buttons across all views
  document.addEventListener("click", (event) => {
    const articleBtn = event.target.closest("button[data-article-id]");
    if (articleBtn) {
      openArticleModal(articleBtn.getAttribute("data-article-id"), articleBtn);
      return;
    }

    const filterMediaBtn = event.target.closest("button[data-filter-media]");
    if (filterMediaBtn) {
      const slug = filterMediaBtn.getAttribute("data-filter-media");
      lexicalMediaSelect.value = slug || "";
      switchView("search");
      lexicalQInput.focus();
    }
  });

  modalCloseBtn.addEventListener("click", closeArticleModal);
  articleModal.addEventListener("click", (event) => {
    if (event.target === articleModal) {
      closeArticleModal();
    }
  });

  // Query form & panels listeners
  questionInput.addEventListener("input", updateCounter);
  questionInput.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      executeQuery();
    }
  });

  similarityRange.addEventListener("input", updateThresholdUI);
  topicSelect.addEventListener("change", updateActiveFiltersCount);
  dateFromInput.addEventListener("change", updateActiveFiltersCount);
  dateToInput.addEventListener("change", updateActiveFiltersCount);

  settingsToggle.addEventListener("click", () =>
    toggleExclusivePanel(settingsPanel, settingsToggle)
  );
  filtersToggle.addEventListener("click", () =>
    toggleExclusivePanel(filtersPanel, filtersToggle)
  );

  document.querySelectorAll("[data-close-panel]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.getAttribute("data-close-panel");
      if (targetId === "settings-panel") {
        setPanelOpen(settingsPanel, settingsToggle, false);
        settingsToggle.focus();
      } else if (targetId === "filters-panel") {
        setPanelOpen(filtersPanel, filtersToggle, false);
        filtersToggle.focus();
      }
    });
  });

  clearFiltersBtn.addEventListener("click", () => {
    topicSelect.value = "";
    dateFromInput.value = "";
    dateToInput.value = "";
    mediaCheckboxes
      .querySelectorAll('input[type="checkbox"]')
      .forEach((cb) => {
        cb.checked = false;
      });
    updateActiveFiltersCount();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      const settingsOpen = !settingsPanel.classList.contains("hidden");
      const filtersOpen = !filtersPanel.classList.contains("hidden");
      closeAllPanels();
      if (settingsOpen) settingsToggle.focus();
      if (filtersOpen) filtersToggle.focus();
    }
  });

  consensusText.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-cite]");
    if (!link) return;
    const cid = link.getAttribute("data-cite");
    const target = document.getElementById(`source-${cid}`);
    if (!target) return;
    document
      .querySelectorAll(".news-card.highlight")
      .forEach((el) => el.classList.remove("highlight"));
    target.classList.add("highlight");
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    executeQuery();
  });

  dailyForm.addEventListener("submit", (event) => {
    event.preventDefault();
    loadDailyNews();
  });
  dailyDateInput.addEventListener("change", loadDailyNews);
  dailyMediaSelect.addEventListener("change", loadDailyNews);
  dailyTopicSelect.addEventListener("change", loadDailyNews);

  lexicalSearchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    runLexicalSearch();
  });

  mediaRefreshBtn.addEventListener("click", loadMediaStatsView);

  const privacyModal = document.getElementById("privacy-modal");
  const privacyOpenBtn = document.getElementById("privacy-open-btn");
  const privacyCloseBtn = document.getElementById("privacy-close-btn");

  if (privacyOpenBtn && privacyModal) {
    privacyOpenBtn.addEventListener("click", () => {
      if (typeof privacyModal.showModal === "function") {
        privacyModal.showModal();
      } else {
        privacyModal.setAttribute("open", "open");
      }
    });
  }
  if (privacyCloseBtn && privacyModal) {
    privacyCloseBtn.addEventListener("click", () => {
      if (typeof privacyModal.close === "function") {
        privacyModal.close();
      } else {
        privacyModal.removeAttribute("open");
      }
    });
  }

  updateCounter();
  updateThresholdUI();
  loadMediaCatalog();
})();

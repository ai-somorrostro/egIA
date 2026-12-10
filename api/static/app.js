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

  const topicSelect = document.getElementById("topic-select");
  const dateFromInput = document.getElementById("date-from");
  const dateToInput = document.getElementById("date-to");
  const mediaCheckboxes = document.getElementById("media-checkboxes");
  const clearFiltersBtn = document.getElementById("clear-filters-btn");

  const mainContent = document.getElementById("main-content");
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

  const rankingSection = document.getElementById("ranking-section");
  const rankingTableBody = document.getElementById("ranking-table-body");

  const sourcesCountBadge = document.getElementById("sources-count-badge");
  const sourcesList = document.getElementById("sources-list");

  const muppetStage = document.getElementById("muppet-stage");
  const muppetFrames = {
    closed: document.getElementById("muppet-closed"),
    half: document.getElementById("muppet-half"),
    open: document.getElementById("muppet-open"),
  };

  let activeTypingTimer = null;
  let activeMouthTimer = null;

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

  function renderMediaCheckboxes(outlets) {
    mediaCheckboxes.innerHTML = "";
    outlets.forEach((outlet) => {
      const label = document.createElement("label");
      label.className = "media-check-item";
      const input = document.createElement("input");
      input.type = "checkbox";
      input.name = "media";
      input.value = outlet.media;
      input.addEventListener("change", updateActiveFiltersCount);
      const span = document.createElement("span");
      span.textContent = outlet.display_name || outlet.media;
      label.appendChild(input);
      label.appendChild(span);
      mediaCheckboxes.appendChild(label);
    });
  }

  async function loadMediaCatalog() {
    try {
      const resp = await fetch("/api/v1/news/media");
      if (!resp.ok) throw new Error("catalog error");
      const rows = await resp.json();
      if (Array.isArray(rows) && rows.length > 0) {
        renderMediaCheckboxes(rows);
        return;
      }
    } catch {
      // Fallback to static outlet list when Postgres catalog is unavailable.
    }
    renderMediaCheckboxes(FALLBACK_OUTLETS);
  }

  function showStatus(kind, message, actionButton = null) {
    statusBanner.className = `status-banner ${kind}`;
    statusBanner.innerHTML = "";
    if (kind === "loading") {
      const spinner = document.createElement("span");
      spinner.className = "spinner-ring";
      spinner.setAttribute("aria-hidden", "true");
      statusBanner.appendChild(spinner);
    }
    const textSpan = document.createElement("span");
    textSpan.textContent = message;
    statusBanner.appendChild(textSpan);
    if (actionButton) {
      statusBanner.appendChild(document.createElement("br"));
      statusBanner.appendChild(actionButton);
    }
    statusBanner.classList.remove("hidden");
  }

  function hideStatus() {
    statusBanner.classList.add("hidden");
    statusBanner.textContent = "";
  }

  function stripMarkdownToPlain(text) {
    if (!text) return "";
    return String(text)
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
      .replace(/\*\*/g, "")
      .trim();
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
      // Color the consensus alignment bar neutrally/consistently so "100% aligns with debunk" doesn't clash with "Falso".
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
    a.href = link.url;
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
      data.synthesis_mode === "llm"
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
            `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Enlace ${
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
            <a href="${escapeHtml(src.url)}" target="_blank" rel="noopener noreferrer">
              ${escapeHtml(src.title)}
            </a>
          </h3>
        </div>
        <p class="news-snippet">${escapeHtml(shortSnippet)}</p>
        <div class="news-card-footer">
          <span>${escapeHtml(authors)} · ${escapeHtml(dateStr)}</span>
          <a class="news-link" href="${escapeHtml(src.url)}" target="_blank" rel="noopener noreferrer">
            Leer noticia →
          </a>
        </div>
      `;
      sourcesList.appendChild(card);
    });
  }

  async function executeQuery(overrideThreshold = null) {
    const question = questionInput.value.trim();
    if (question.length < 3) {
      showStatus("error", "Escribe una pregunta de al menos 3 caracteres.");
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
      showStatus(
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
    showStatus(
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
        showStatus(
          "empty",
          `${body.consensus_summary} (ninguna noticia relevante superó el ${thresholdPct}%).`,
          retryBtn
        );
        return;
      }

      hideStatus();
      renderVerdictBlock(body);
      renderRealityBlock(body.fact_check || {});
      renderConsensusBlock(body);
      renderRankingTable(body.fact_check || {});
      renderSources(body.sources || []);
      resultsSection.classList.remove("hidden");
    } catch (err) {
      showStatus(
        "error",
        `No se pudo completar la consulta: ${err instanceof Error ? err.message : String(err)}`
      );
    } finally {
      submitBtn.disabled = false;
    }
  }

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

  updateCounter();
  updateThresholdUI();
  loadMediaCatalog();
})();

/* ==========================================================================
   egIA — Inicialización de reveal.js 5.1, contadores y pasos de código
   ========================================================================== */

import Reveal from "https://cdn.jsdelivr.net/npm/reveal.js@5.1.0/dist/reveal.esm.js";
import RevealHighlight from "https://cdn.jsdelivr.net/npm/reveal.js@5.1.0/plugin/highlight/highlight.esm.js";
import RevealNotes from "https://cdn.jsdelivr.net/npm/reveal.js@5.1.0/plugin/notes/notes.esm.js";

const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const IS_PRINT_PDF = window.location.search.includes("print-pdf");

function formatCounterValue(value, decimals, useSpanishComma) {
  const fixed = value.toFixed(decimals);
  return useSpanishComma ? fixed.replace(".", ",") : fixed;
}

function animateCounters(slide) {
  if (!slide) return;
  const counters = slide.querySelectorAll("[data-count-to]");

  counters.forEach((el) => {
    const target = Number.parseFloat(el.dataset.countTo || "0");
    const from = Number.parseFloat(el.dataset.countFrom || "0");
    const decimals = Number.parseInt(el.dataset.decimals || "0", 10);
    const prefix = el.dataset.prefix || "";
    const suffix = el.dataset.suffix || "";
    const useEs = el.dataset.locale === "es";

    if (REDUCED_MOTION || IS_PRINT_PDF) {
      el.textContent = `${prefix}${formatCounterValue(target, decimals, useEs)}${suffix}`;
      return;
    }

    const duration = Number.parseInt(el.dataset.duration || "850", 10);
    const start = performance.now();

    function tick(now) {
      const elapsed = now - start;
      const progress = Math.min(elapsed / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = from + (target - from) * eased;

      el.textContent = `${prefix}${formatCounterValue(current, decimals, useEs)}${suffix}`;

      if (progress < 1) {
        requestAnimationFrame(tick);
      } else {
        el.textContent = `${prefix}${formatCounterValue(target, decimals, useEs)}${suffix}`;
      }
    }

    requestAnimationFrame(tick);
  });
}

function parseLineSpec(spec) {
  const active = new Set();
  for (const part of String(spec || "").split(",")) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    if (trimmed.includes("-")) {
      const [a, b] = trimmed.split("-").map((n) => Number.parseInt(n, 10));
      if (!Number.isNaN(a) && !Number.isNaN(b)) {
        for (let i = Math.min(a, b); i <= Math.max(a, b); i += 1) active.add(i);
      }
    } else {
      const n = Number.parseInt(trimmed, 10);
      if (!Number.isNaN(n)) active.add(n);
    }
  }
  return active;
}

function syncCodeHighlights(slide) {
  if (!slide) return;
  const code = slide.querySelector("code[data-highlight-steps]");
  if (!code) return;

  const steps = code.dataset.highlightSteps
    .split("|")
    .map((s) => s.trim())
    .filter(Boolean);
  if (!steps.length) return;

  const visibleSteps = slide.querySelectorAll("[data-code-step].visible").length;
  const activeSpec = steps[Math.min(visibleSteps, steps.length - 1)];
  const activeLines = parseLineSpec(activeSpec);

  const rows = code.querySelectorAll("table.hljs-ln tbody > tr, table.hljs-ln tr");
  if (!rows.length) return;

  code.classList.add("has-highlights");
  rows.forEach((tr, idx) => {
    tr.classList.toggle("highlight-line", activeLines.has(idx + 1));
  });
}

function activateSlide(slide, prevSlide) {
  document.querySelectorAll(".reveal .slides section.is-active-slide").forEach((s) => {
    if (s !== slide) s.classList.remove("is-active-slide");
  });

  if (!slide) return;

  const isAutoAnimatePair =
    prevSlide &&
    prevSlide.hasAttribute("data-auto-animate") &&
    slide.hasAttribute("data-auto-animate");

  if (!isAutoAnimatePair) {
    slide.classList.remove("is-active-slide");
    void slide.offsetWidth;
  }
  slide.classList.add("is-active-slide");

  animateCounters(slide);
  syncCodeHighlights(slide);
}

const deck = new Reveal({
  width: 1920,
  height: 1080,
  margin: 0.05,
  minScale: 0.2,
  maxScale: 2.0,

  controls: true,
  controlsLayout: "edges",
  controlsBackArrows: "faded",
  progress: true,
  slideNumber: "c/t",
  hash: true,
  keyboard: true,
  center: false,

  transition: "fade",
  transitionSpeed: "default",

  autoAnimate: true,
  autoAnimateDuration: 0.45,
  autoAnimateEasing: "cubic-bezier(0.22, 1, 0.36, 1)",
  autoAnimateUnmatched: true,

  pdfSeparateFragments: false,
  plugins: [RevealHighlight, RevealNotes],
});

deck.initialize().then(() => {
  if (IS_PRINT_PDF) {
    document.querySelectorAll(".reveal .slides section").forEach((slide) => {
      slide.classList.add("is-active-slide");
      animateCounters(slide);
      syncCodeHighlights(slide);
    });
    return;
  }

  activateSlide(deck.getCurrentSlide(), null);
  setTimeout(() => syncCodeHighlights(deck.getCurrentSlide()), 60);
  deck.on("slidechanged", (event) => {
    activateSlide(event.currentSlide, event.previousSlide);
  });
  deck.on("fragmentshown", () => syncCodeHighlights(deck.getCurrentSlide()));
  deck.on("fragmenthidden", () => syncCodeHighlights(deck.getCurrentSlide()));
});

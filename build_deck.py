"""Generate the egIA presentation deck (presentation.pptx).

Run:
    /tmp/deck-venv/bin/python build_deck.py
"""

from __future__ import annotations

from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

# ---------------------------------------------------------------------------
# Design constants: 16:9 canvas, single accent color + neutral palette, 2 fonts
# ---------------------------------------------------------------------------

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

MARGIN_X = Inches(0.75)
CONTENT_W = Inches(11.833)
HEADER_TOP = Inches(0.42)

# Palette: one accent (dark teal) + light neutral surfaces & dark slate ink
BG_COLOR = RGBColor(0xF4, 0xF7, 0xF8)
SURFACE_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
SURFACE_MUTED = RGBColor(0xE8, 0xEF, 0xF2)
ACCENT_TINT = RGBColor(0xDF, 0xF0, 0xF3)
ACCENT = RGBColor(0x08, 0x4C, 0x61)
ACCENT_DARK = RGBColor(0x05, 0x32, 0x40)
INK_DARK = RGBColor(0x0F, 0x17, 0x2A)
INK_MUTED = RGBColor(0x47, 0x55, 0x69)
BORDER_LIGHT = RGBColor(0xCB, 0xD5, 0xE1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT_SANS = "Lato"
FONT_MONO = "DejaVu Sans Mono"

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_PATH = ROOT_DIR / "presentation.pptx"


# ---------------------------------------------------------------------------
# Low-level shape & text helpers
# ---------------------------------------------------------------------------


def set_slide_background(slide, color: RGBColor = BG_COLOR) -> None:
    """Apply a solid background color to a slide."""
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def set_notes(slide, text: str) -> None:
    """Set speaker notes for the presenter."""
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.text = text.strip()


def add_rect(
    slide,
    left,
    top,
    width,
    height,
    *,
    fill: RGBColor | None = SURFACE_WHITE,
    border: RGBColor | None = BORDER_LIGHT,
    border_pt: float = 1.0,
    rounded: bool = True,
):
    """Add a crisp rectangle or rounded rectangle shape."""
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(
        shape_type,
        int(round(left)),
        int(round(top)),
        int(round(width)),
        int(round(height)),
    )
    if rounded:
        shape.adjustments[0] = 0.06
    if fill is not None:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    else:
        shape.fill.background()
    if border is not None:
        shape.line.color.rgb = border
        shape.line.width = Pt(border_pt)
    else:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def add_textbox(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    *,
    font_size: int = 18,
    bold: bool = False,
    color: RGBColor = INK_DARK,
    font_name: str = FONT_SANS,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    valign: MSO_ANCHOR = MSO_ANCHOR.TOP,
    margin_lr: float = 0.08,
    margin_tb: float = 0.04,
):
    """Add a clean text box with explicit typography and zero overflow padding."""
    tb = slide.shapes.add_textbox(
        int(round(left)),
        int(round(top)),
        int(round(width)),
        int(round(height)),
    )
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(margin_lr)
    tf.margin_right = Inches(margin_lr)
    tf.margin_top = Inches(margin_tb)
    tf.margin_bottom = Inches(margin_tb)
    lines = text.split("\n")
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        run = p.add_run()
        run.text = line
        run.font.name = font_name
        run.font.size = Pt(font_size)
        run.font.bold = bold
        run.font.color.rgb = color
    return tb


def add_card_text(
    shape,
    title: str,
    subtitle: str = "",
    *,
    title_size: int = 18,
    sub_size: int = 15,
    title_color: RGBColor = INK_DARK,
    sub_color: RGBColor = INK_MUTED,
    title_font: str = FONT_SANS,
    sub_font: str = FONT_SANS,
    align: PP_ALIGN = PP_ALIGN.CENTER,
    valign: MSO_ANCHOR = MSO_ANCHOR.MIDDLE,
    space_after_pt: int = 4,
) -> None:
    """Populate text inside an existing rectangle/card shape."""
    tf = shape.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.14)
    tf.margin_right = Inches(0.14)
    tf.margin_top = Inches(0.08)
    tf.margin_bottom = Inches(0.08)

    p0 = tf.paragraphs[0]
    p0.alignment = align
    p0.space_after = Pt(space_after_pt if subtitle else 0)
    r0 = p0.add_run()
    r0.text = title
    r0.font.name = title_font
    r0.font.size = Pt(title_size)
    r0.font.bold = True
    r0.font.color.rgb = title_color

    if subtitle:
        for line in subtitle.split("\n"):
            p1 = tf.add_paragraph()
            p1.alignment = align
            p1.space_after = Pt(2)
            r1 = p1.add_run()
            r1.text = line
            r1.font.name = sub_font
            r1.font.size = Pt(sub_size)
            r1.font.bold = False
            r1.font.color.rgb = sub_color


def fit_badge_width(text: str, min_inches: float = 1.4, font_size: int = 14) -> float:
    """Compute a safe single-line badge width in inches."""
    char_w = 0.118 * (font_size / 14.0)
    return max(min_inches, len(text) * char_w + 0.55)


def add_badge(
    slide,
    left,
    top,
    width,
    height,
    text: str,
    *,
    fill: RGBColor = ACCENT_TINT,
    text_color: RGBColor = ACCENT,
    font_size: int = 14,
    font_name: str = FONT_SANS,
):
    """Add a pill-like tag badge (>= 14pt)."""
    box = add_rect(slide, left, top, width, height, fill=fill, border=None, rounded=True)
    box.adjustments[0] = 0.45
    tf = box.text_frame
    tf.word_wrap = False
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = Inches(0.12)
    tf.margin_right = Inches(0.12)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = font_name
    r.font.size = Pt(font_size)
    r.font.bold = True
    r.font.color.rgb = text_color
    return box


def add_arrow(
    slide,
    x1,
    y1,
    x2,
    y2,
    *,
    color: RGBColor = ACCENT,
    width_pt: float = 2.25,
    dashed: bool = False,
    arrowhead: bool = True,
):
    """Add a native straight connector with an optional arrowhead."""
    conn = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT,
        int(round(x1)),
        int(round(y1)),
        int(round(x2)),
        int(round(y2)),
    )
    conn.line.color.rgb = color
    conn.line.width = Pt(width_pt)
    ln = conn.line._get_or_add_ln()
    if dashed:
        prst_dash = etree.SubElement(ln, qn("a:prstDash"))
        prst_dash.set("val", "dash")
    if arrowhead:
        tail_end = etree.SubElement(ln, qn("a:tailEnd"))
        tail_end.set("type", "triangle")
        tail_end.set("w", "med")
        tail_end.set("len", "med")
    conn.shadow.inherit = False
    return conn


def add_slide_header(
    slide,
    tag: str,
    headline: str,
    *,
    min_tag_width: float = 2.2,
) -> None:
    """Standard header used across content slides: eyebrow badge + <=8-word headline."""
    word_count = len(headline.split())
    if word_count > 8:
        raise ValueError(f"Headline exceeds 8 words ({word_count}): {headline!r}")

    badge_w = fit_badge_width(tag, min_inches=min_tag_width, font_size=14)
    add_badge(
        slide,
        MARGIN_X,
        HEADER_TOP,
        Inches(badge_w),
        Inches(0.38),
        tag,
        fill=ACCENT_TINT,
        text_color=ACCENT,
        font_size=14,
    )
    add_textbox(
        slide,
        MARGIN_X,
        Inches(0.90),
        CONTENT_W,
        Inches(0.76),
        headline,
        font_size=32,
        bold=True,
        color=INK_DARK,
        margin_lr=0.0,
        margin_tb=0.0,
    )
    add_rect(
        slide,
        MARGIN_X,
        Inches(1.68),
        CONTENT_W,
        Inches(0.025),
        fill=BORDER_LIGHT,
        border=None,
        rounded=False,
    )


# ---------------------------------------------------------------------------
# SLIDES 1-8
# ---------------------------------------------------------------------------


def build_title_slide(prs: Presentation) -> None:
    """Slide 1: Title slide."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)

    add_rect(slide, Inches(0), Inches(0), Inches(0.28), SLIDE_H, fill=ACCENT, border=None, rounded=False)

    add_badge(
        slide,
        Inches(1.0),
        Inches(1.85),
        Inches(2.8),
        Inches(0.44),
        "PROYECTO egIA",
        fill=ACCENT_TINT,
        text_color=ACCENT,
        font_size=14,
    )
    add_textbox(
        slide,
        Inches(1.0),
        Inches(2.58),
        Inches(11.3),
        Inches(2.00),
        "egIA: prensa comparada con hechos verificados",
        font_size=46,
        bold=True,
        color=INK_DARK,
        margin_lr=0.0,
    )
    add_rect(
        slide,
        Inches(1.0),
        Inches(4.78),
        Inches(2.4),
        Inches(0.05),
        fill=ACCENT,
        border=None,
        rounded=False,
    )
    add_textbox(
        slide,
        Inches(1.0),
        Inches(5.05),
        Inches(10.5),
        Inches(0.65),
        "14 medios digitales  ·  IA local  ·  Google Fact Check",
        font_size=22,
        bold=False,
        color=INK_MUTED,
        margin_lr=0.0,
    )

    set_notes(
        slide,
        "Presentamos egIA: un asistente de verificación informativa sobre 14 medios digitales españoles y gallegos, con IA local y contraste en Google Fact Check.\n"
        "Primero resumiré de qué va el proyecto y después pasaremos a la arquitectura técnica: nodos, Docker, PostgreSQL y pipeline de datos.",
    )


def build_slide_2_project_overview(prs: Presentation) -> None:
    """Slide 2: Single overview slide explaining what the project is about."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)
    add_slide_header(slide, "VISIÓN GENERAL", "Asistente local que contrasta prensa y verificación")

    steps = [
        ("1 · PREGUNTA", "Duda o afirmación", "Filtros por medio,\ntema y fecha"),
        ("2 · COBERTURA", "14 medios diarios", "Búsqueda semántica\ny léxica"),
        ("3 · CONSENSO", "Síntesis con citas", "Acuerdos y matices\n[P1] [P2]"),
        ("4 · CONTRASTE", "Google Fact Check", "Veredicto y ranking\npor cabecera"),
    ]
    w = Inches(2.58)
    h = Inches(2.68)
    gap = Inches(0.50)
    y = Inches(2.02)

    xs = [MARGIN_X + i * (w + gap) for i in range(4)]
    for idx, (badge, title, sub) in enumerate(steps):
        is_mid = idx in (1, 2)
        add_rect(
            slide,
            xs[idx],
            y,
            w,
            h,
            fill=ACCENT_TINT if is_mid else SURFACE_WHITE,
            border=ACCENT if is_mid else BORDER_LIGHT,
            border_pt=1.5 if is_mid else 1.0,
        )
        add_badge(
            slide,
            xs[idx] + Inches(0.24),
            y + Inches(0.20),
            w - Inches(0.48),
            Inches(0.36),
            badge,
            fill=ACCENT if is_mid else SURFACE_MUTED,
            text_color=WHITE if is_mid else ACCENT,
            font_size=14,
        )
        add_textbox(
            slide,
            xs[idx] + Inches(0.18),
            y + Inches(0.70),
            w - Inches(0.36),
            Inches(0.88),
            title,
            font_size=20,
            bold=True,
            color=INK_DARK,
            align=PP_ALIGN.CENTER,
            valign=MSO_ANCHOR.MIDDLE,
        )
        add_textbox(
            slide,
            xs[idx] + Inches(0.18),
            y + Inches(1.64),
            w - Inches(0.36),
            Inches(0.88),
            sub,
            font_size=16,
            bold=False,
            color=INK_MUTED,
            align=PP_ALIGN.CENTER,
            valign=MSO_ANCHOR.TOP,
        )

    for i in range(3):
        add_arrow(
            slide,
            xs[i] + w + Inches(0.06),
            y + h / 2,
            xs[i + 1] - Inches(0.06),
            y + h / 2,
            width_pt=2.5,
        )

    kpis = [
        ("+9.000 artículos", "Corpus diario · 10:00 y 17:00"),
        ("100% local", "IA y datos en servidor propio"),
        ("Portal web (/)", "4 vistas + enlaces a fuentes"),
    ]
    kw = Inches(3.72)
    kh = Inches(1.75)
    kgap = Inches(0.335)
    ky = Inches(5.05)
    for idx, (num, desc) in enumerate(kpis):
        kx = MARGIN_X + idx * (kw + kgap)
        card = add_rect(slide, kx, ky, kw, kh, fill=SURFACE_WHITE, border=BORDER_LIGHT)
        add_rect(slide, kx, ky, Inches(0.10), kh, fill=ACCENT, border=None, rounded=False)
        add_card_text(
            card,
            num,
            desc,
            title_size=26,
            sub_size=16,
            title_color=ACCENT,
            sub_color=INK_MUTED,
            align=PP_ALIGN.CENTER,
        )

    set_notes(
        slide,
        "Explicar oralmente de qué va egIA apoyándose en este esquema:\n"
        "- Problema: contrastar manualmente 14 medios digitales ante un rumor o noticia es lento; nuestro corpus ya supera los +9.000 artículos actualizados a las 10:00 y 17:00.\n"
        "- Flujo: el usuario pregunta en el portal (/), egIA busca cobertura similar, redacta el consenso común citando [P1] [P2] y contrasta con Google Fact Check generando un ranking por medio.\n"
        "- Diferencial y demo: privacidad 100% local en servidor propio y trazabilidad directa al medio original (4 vistas: Verificar, Noticias del día, Búsqueda léxica y Medios).",
    )


def build_section_divider(
    prs: Presentation,
    tag: str,
    headline: str,
    left_label: str,
    right_label: str,
    notes: str,
) -> None:
    """Slide 3: Transition slide to the technical architecture."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)

    banner = add_rect(
        slide,
        MARGIN_X,
        Inches(1.35),
        CONTENT_W,
        Inches(2.55),
        fill=ACCENT,
        border=None,
        rounded=True,
    )
    banner.adjustments[0] = 0.04
    add_badge(
        slide,
        Inches(1.25),
        Inches(1.70),
        Inches(fit_badge_width(tag, min_inches=2.6)),
        Inches(0.38),
        tag,
        fill=ACCENT_DARK,
        text_color=WHITE,
        font_size=14,
    )
    add_textbox(
        slide,
        Inches(1.25),
        Inches(2.30),
        Inches(10.8),
        Inches(1.2),
        headline,
        font_size=36,
        bold=True,
        color=WHITE,
        margin_lr=0.0,
    )

    tracks = [
        ("INFRAESTRUCTURA Y DATOS", left_label),
        ("PIPELINE DE DATOS", right_label),
    ]
    box_w = Inches(5.70)
    for idx, (kicker, title) in enumerate(tracks):
        left = MARGIN_X + idx * (box_w + Inches(0.433))
        card = add_rect(
            slide,
            left,
            Inches(4.35),
            box_w,
            Inches(1.85),
            fill=SURFACE_WHITE,
            border=BORDER_LIGHT,
        )
        add_card_text(
            card,
            kicker,
            title,
            title_size=15,
            sub_size=22,
            title_color=ACCENT,
            sub_color=INK_DARK,
            align=PP_ALIGN.LEFT,
            space_after_pt=8,
        )

    set_notes(slide, notes)


def build_slide_4_global_arch(prs: Presentation) -> None:
    """Slide 4: Global architecture across nodes/clusters."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)
    add_slide_header(slide, "INFRAESTRUCTURA", "Tres grupos de nodos separan cómputo y datos")

    src_box = add_rect(slide, MARGIN_X, Inches(2.15), Inches(2.45), Inches(1.85), fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_card_text(src_box, "14 medios web", title_size=20)

    gfc_box = add_rect(slide, MARGIN_X, Inches(4.55), Inches(2.45), Inches(1.85), fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_card_text(gfc_box, "Google Fact Check", title_size=20)

    add_rect(slide, Inches(3.80), Inches(2.02), Inches(4.45), Inches(4.65), fill=ACCENT_TINT, border=ACCENT, border_pt=2.0)
    add_badge(slide, Inches(4.02), Inches(2.22), Inches(4.01), Inches(0.38), "NODO GPU · clusteregia", fill=ACCENT, text_color=WHITE, font_size=14)

    gpu_blocks = [
        ("Ingesta y proceso", "Firecrawl · Kafka · Prefect"),
        ("Modelos vLLM", "Embeddings · LLM"),
        ("Portal y API", "FastAPI"),
    ]
    for idx, (bt, bs) in enumerate(gpu_blocks):
        sub_box = add_rect(
            slide,
            Inches(4.02),
            Inches(2.82) + idx * Inches(1.22),
            Inches(4.01),
            Inches(1.02),
            fill=SURFACE_WHITE,
            border=BORDER_LIGHT,
        )
        add_card_text(sub_box, bt, bs, title_size=18, sub_size=15)

    es_box = add_rect(slide, Inches(8.85), Inches(2.02), Inches(3.73), Inches(1.75), fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_card_text(
        es_box,
        "Cluster ES egia (3 nodos)",
        "node-1 · node-2 · node-3",
        title_size=18,
        sub_size=15,
    )

    kib_box = add_rect(slide, Inches(8.85), Inches(3.98), Inches(3.73), Inches(1.50), fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_card_text(
        kib_box,
        "Nodo kibana",
        "PostgreSQL · Kibana",
        title_size=18,
        sub_size=15,
    )

    log_box = add_rect(slide, Inches(8.85), Inches(5.70), Inches(3.73), Inches(0.97), fill=SURFACE_MUTED, border=BORDER_LIGHT)
    add_card_text(
        log_box,
        "Logstash",
        title_size=18,
    )

    add_arrow(slide, Inches(3.20), Inches(3.07), Inches(3.80), Inches(3.30), width_pt=2.2)
    add_arrow(slide, Inches(3.20), Inches(5.47), Inches(3.80), Inches(5.70), width_pt=2.2)
    add_arrow(slide, Inches(8.25), Inches(3.35), Inches(8.85), Inches(2.90), width_pt=2.2)
    add_arrow(slide, Inches(8.25), Inches(4.55), Inches(8.85), Inches(4.73), width_pt=2.2)
    add_arrow(slide, Inches(8.25), Inches(5.75), Inches(8.85), Inches(6.18), width_pt=2.0, dashed=True)

    set_notes(
        slide,
        "La topología separa cómputo y almacenamiento: el nodo GPU (clusteregia) ejecuta Docker Compose con scraping (14 medios), pipeline, vLLM (con dos modelos locales: uno de embeddings y un LLM, cuyo detalle explicará mi compañero) y FastAPI (:8080).\n"
        "Elasticsearch corre en un clúster dedicado de 3 nodos (node-1, node-2, node-3). El nodo kibana aloja PostgreSQL 16 (:5432) y Kibana (:5601); las consultas se registran asíncronamente en Logstash (:5050) y las verificaciones consultan Google Fact Check.",
    )


def build_slide_5_docker(prs: Presentation) -> None:
    """Slide 5: Containerization (Docker Compose setup)."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)
    add_slide_header(slide, "CONTENEDORES", "Trece contenedores en dos archivos Docker Compose")

    add_rect(slide, MARGIN_X, Inches(1.98), Inches(8.55), Inches(4.95), fill=SURFACE_WHITE, border=ACCENT, border_pt=1.5)
    compose_badge = "docker-compose.yml · 12 servicios + 3 volúmenes"
    add_badge(
        slide,
        Inches(0.95),
        Inches(2.15),
        Inches(fit_badge_width(compose_badge, min_inches=5.4)),
        Inches(0.36),
        compose_badge,
        fill=ACCENT,
        text_color=WHITE,
        font_size=14,
    )

    groups = [
        ("SCRAPING FIRECRAWL (5)", ["firecrawl-api (:3002)", "playwright-service (:3000)", "redis  ·  rabbitmq", "nuq-postgres (cola interna)"]),
        ("PIPELINE STREAMING (4)", ["kafka (3.9.0 KRaft :9092)", "prefect-server (:4200)", "pipeline-scheduler", "pipeline-consumer"]),
        ("MODELOS Y API (3)", ["vllm (Embeddings :8000)", "vllm-llm (LLM :8001)", "api (FastAPI :8080)", "vol: hf · kafka · prefect"]),
    ]
    gw = Inches(2.58)
    gx0 = Inches(0.95)
    ggap = Inches(0.20)
    for idx, (gtitle, items) in enumerate(groups):
        gx = gx0 + idx * (gw + ggap)
        add_rect(slide, gx, Inches(2.70), gw, Inches(3.98), fill=BG_COLOR, border=BORDER_LIGHT)
        add_textbox(slide, gx + Inches(0.14), Inches(2.84), gw - Inches(0.28), Inches(0.36), gtitle, font_size=14, bold=True, color=ACCENT)
        for j, item in enumerate(items):
            is_vol = item.startswith("vol:")
            box = add_rect(
                slide,
                gx + Inches(0.14),
                Inches(3.32) + j * Inches(0.82),
                gw - Inches(0.28),
                Inches(0.66),
                fill=SURFACE_MUTED if is_vol else SURFACE_WHITE,
                border=BORDER_LIGHT,
            )
            add_card_text(
                box,
                item,
                title_size=14,
                title_font=FONT_MONO,
                title_color=ACCENT_DARK if is_vol else INK_DARK,
            )

    add_rect(slide, Inches(9.60), Inches(1.98), Inches(2.98), Inches(4.95), fill=ACCENT_TINT, border=ACCENT, border_pt=1.5)
    add_badge(slide, Inches(9.78), Inches(2.15), Inches(2.62), Inches(0.36), "docker/postgres (1)", fill=ACCENT_DARK, text_color=WHITE, font_size=14)

    pg_card = add_rect(slide, Inches(9.80), Inches(2.75), Inches(2.58), Inches(2.10), fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_card_text(
        pg_card,
        "egia-postgres",
        "postgres:16-alpine\nnetwork_mode: host\npuerto :5432",
        title_size=20,
        sub_size=15,
        sub_font=FONT_MONO,
    )

    pg_note = add_rect(slide, Inches(9.80), Inches(5.10), Inches(2.58), Inches(1.58), fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_card_text(
        pg_note,
        "Init SQL integrado",
        "01_schema.sql\n02_seed_catalogs.sql",
        title_size=16,
        sub_size=14,
        sub_font=FONT_MONO,
        title_color=ACCENT,
    )

    set_notes(
        slide,
        "El stack principal en docker-compose.yml levanta 12 servicios sobre la red bridge backend (5 de Firecrawl, 4 de Kafka KRaft/Prefect y 3 de modelos/API) más 3 volúmenes nombrados persistentes: huggingface-cache (no redescargar modelos), kafka-data (topics/offsets) y prefect-data (historial).\n"
        "Kafka en modo KRaft gestiona sus propios metadatos sin necesitar un contenedor ZooKeeper adicional.\n"
        "El archivo docker/postgres/docker-compose.yml vive en el mismo repositorio Git por coherencia de infraestructura como código, pero se despliega en el nodo kibana con network_mode: host.",
    )


def build_slide_6_postgres(prs: Presentation) -> None:
    """Slide 6: PostgreSQL 16 relational store alongside Elasticsearch."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)
    add_slide_header(slide, "POSTGRESQL 16", "Fuente de verdad relacional junto a Elasticsearch")

    top_w = Inches(5.72)
    top_h = Inches(1.42)
    top_y = Inches(1.98)
    top_gap = Inches(0.393)

    es_card = add_rect(slide, MARGIN_X, top_y, top_w, top_h, fill=ACCENT_TINT, border=ACCENT, border_pt=1.5)
    add_card_text(
        es_card,
        "Elasticsearch  ->  Vectores",
        "Búsqueda semántica por significado entre fragmentos",
        title_size=21,
        sub_size=16,
        title_color=ACCENT_DARK,
        sub_color=INK_DARK,
    )

    pg_card = add_rect(slide, MARGIN_X + top_w + top_gap, top_y, top_w, top_h, fill=ACCENT, border=None)
    add_card_text(
        pg_card,
        "PostgreSQL 16  ->  Fuente de verdad",
        "Artículos completos, relaciones, catálogos y búsqueda exacta",
        title_size=21,
        sub_size=16,
        title_color=WHITE,
        sub_color=ACCENT_TINT,
    )

    pillars = [
        ("ESTRUCTURA", "10 tablas y catálogos", "Noticias completas, 14 medios,\n7 temáticas, autores y fact-checks"),
        ("INTEGRIDAD", "Carga sin duplicados", "Sincronización atómica desde Parquet\ncon actualización ante conflictos"),
        ("CONSULTA", "Búsqueda léxica", "Índices de texto en español (GIN)\ny similitud por trigramas (pg_trgm)"),
    ]
    cw = Inches(3.72)
    ch = Inches(3.15)
    cgap = Inches(0.336)
    cy = Inches(3.70)
    for idx, (badge, title, sub) in enumerate(pillars):
        cx = MARGIN_X + idx * (cw + cgap)
        add_rect(slide, cx, cy, cw, ch, fill=SURFACE_WHITE, border=BORDER_LIGHT)
        add_badge(
            slide,
            cx + Inches(0.24),
            cy + Inches(0.26),
            Inches(fit_badge_width(badge, min_inches=1.6)),
            Inches(0.36),
            badge,
            fill=ACCENT_TINT,
            text_color=ACCENT,
        )
        add_textbox(
            slide,
            cx + Inches(0.24),
            cy + Inches(0.82),
            cw - Inches(0.48),
            Inches(0.76),
            title,
            font_size=22,
            bold=True,
            color=INK_DARK,
            valign=MSO_ANCHOR.MIDDLE,
        )
        add_textbox(
            slide,
            cx + Inches(0.24),
            cy + Inches(1.66),
            cw - Inches(0.48),
            Inches(1.25),
            sub,
            font_size=16,
            color=INK_MUTED,
        )

    set_notes(
        slide,
        "PostgreSQL 16 complementa a Elasticsearch: ES resuelve la búsqueda semántica por vectores y PostgreSQL actúa como fuente de verdad relacional (10 tablas con artículos, 14 medios, 7 temáticas, autores, etiquetas y fact-checks).\n"
        "Evita duplicados con carga atómica COPY + actualización por conflicto y habilita la búsqueda léxica exacta en español.",
    )


def build_slide_8_pipeline_overview(prs: Presentation) -> None:
    """Slide 8: End-to-end data pipeline overview (clean stage names without sub-labels)."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)
    add_slide_header(slide, "PIPELINE DE DATOS", "Siete etapas convierten portadas web en conocimiento")

    stages = [
        ("01", "Firecrawl"),
        ("02", "Kafka"),
        ("03", "Prefect"),
        ("04", "Limpieza Polars"),
        ("05", "PostgreSQL"),
        ("06", "Chunking"),
        ("07", "Embeddings + ES"),
    ]

    w = Inches(2.58)
    h = Inches(1.70)
    gap_x = Inches(0.50)
    top_y = Inches(2.08)
    bot_y = Inches(4.42)

    for i in range(4):
        x = MARGIN_X + i * (w + gap_x)
        num, name = stages[i]
        add_rect(slide, x, top_y, w, h, fill=SURFACE_WHITE, border=BORDER_LIGHT)
        add_badge(slide, x + Inches(0.18), top_y + Inches(0.18), Inches(0.66), Inches(0.34), num, fill=ACCENT, text_color=WHITE)
        add_textbox(
            slide,
            x + Inches(0.18),
            top_y + Inches(0.66),
            w - Inches(0.36),
            Inches(0.82),
            name,
            font_size=22,
            bold=True,
            color=INK_DARK,
            valign=MSO_ANCHOR.MIDDLE,
        )
        if i < 3:
            add_arrow(slide, x + w + Inches(0.06), top_y + h / 2, x + w + gap_x - Inches(0.06), top_y + h / 2, width_pt=2.2)

    mid_y = Inches(4.10)
    x4_mid = MARGIN_X + 3 * (w + gap_x) + w / 2
    x5_mid = MARGIN_X + w / 2
    add_arrow(slide, x4_mid, top_y + h + Inches(0.03), x4_mid, mid_y, width_pt=2.0, dashed=True, arrowhead=False)
    add_arrow(slide, x4_mid, mid_y, x5_mid, mid_y, width_pt=2.0, dashed=True, arrowhead=False)
    add_arrow(slide, x5_mid, mid_y, x5_mid, bot_y - Inches(0.04), width_pt=2.0, dashed=True, arrowhead=True)

    for j in range(3):
        x = MARGIN_X + j * (w + gap_x)
        num, name = stages[4 + j]
        is_last = j == 2
        add_rect(
            slide,
            x,
            bot_y,
            w,
            h,
            fill=ACCENT_TINT if is_last else SURFACE_WHITE,
            border=ACCENT if is_last else BORDER_LIGHT,
        )
        add_badge(slide, x + Inches(0.18), bot_y + Inches(0.18), Inches(0.66), Inches(0.34), num, fill=ACCENT, text_color=WHITE)
        add_textbox(
            slide,
            x + Inches(0.18),
            bot_y + Inches(0.66),
            w - Inches(0.36),
            Inches(0.82),
            name,
            font_size=22,
            bold=True,
            color=INK_DARK,
            valign=MSO_ANCHOR.MIDDLE,
        )
        if j < 2:
            add_arrow(slide, x + w + Inches(0.06), bot_y + h / 2, x + w + gap_x - Inches(0.06), bot_y + h / 2, width_pt=2.2)

    vol = add_rect(slide, MARGIN_X + 3 * (w + gap_x), bot_y, w, h, fill=ACCENT, border=None)
    add_card_text(vol, "+21.000 chunks", "+9.000 artículos\n14 medios activos", title_size=24, sub_size=15, title_color=WHITE, sub_color=ACCENT_TINT)

    set_notes(
        slide,
        "Recorrido completo de datos en 7 etapas; a continuación veremos una diapositiva breve por cada etapa:\n"
        "01 Firecrawl -> 02 Kafka -> 03 Prefect -> 04 Limpieza Polars -> 05 PostgreSQL -> 06 Chunking -> 07 Embeddings + ES.",
    )


PIPELINE_STAGE_NAMES = [
    ("01", "Firecrawl"),
    ("02", "Kafka"),
    ("03", "Prefect"),
    ("04", "Polars"),
    ("05", "PostgreSQL"),
    ("06", "Chunking"),
    ("07", "ES + Embed"),
]


def build_pipeline_stage_slide(
    prs: Presentation,
    *,
    stage_idx: int,
    headline: str,
    input_title: str,
    input_sub: str,
    proc_title: str,
    proc_sub: str,
    output_title: str,
    output_sub: str,
    cards: list[tuple[str, str, str]],
    notes: str,
) -> None:
    """Build a uniform, crisp slide for one stage (01..07) of the data pipeline."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide, BG_COLOR)
    num, _ = PIPELINE_STAGE_NAMES[stage_idx]
    add_slide_header(slide, f"ETAPA {num} / 07", headline, min_tag_width=2.0)

    # Top flow strip: Entrada -> Proceso -> Salida
    fw = Inches(3.52)
    fh = Inches(1.52)
    fgap = Inches(0.636)
    fy = Inches(1.96)
    flow_items = [
        ("ENTRADA", input_title, input_sub, False),
        ("PROCESO", proc_title, proc_sub, True),
        ("SALIDA", output_title, output_sub, False),
    ]
    fxs = [MARGIN_X + i * (fw + fgap) for i in range(3)]
    for idx, (kicker, title, sub, highlight) in enumerate(flow_items):
        add_rect(
            slide,
            fxs[idx],
            fy,
            fw,
            fh,
            fill=ACCENT_TINT if highlight else SURFACE_WHITE,
            border=ACCENT if highlight else BORDER_LIGHT,
            border_pt=1.8 if highlight else 1.0,
        )
        add_badge(
            slide,
            fxs[idx] + Inches(0.18),
            fy + Inches(0.16),
            Inches(1.35),
            Inches(0.30),
            kicker,
            fill=ACCENT if highlight else SURFACE_MUTED,
            text_color=WHITE if highlight else ACCENT,
            font_size=14,
        )
        add_textbox(
            slide,
            fxs[idx] + Inches(0.18),
            fy + Inches(0.54),
            fw - Inches(0.36),
            Inches(0.42),
            title,
            font_size=18,
            bold=True,
            color=INK_DARK,
        )
        add_textbox(
            slide,
            fxs[idx] + Inches(0.18),
            fy + Inches(0.96),
            fw - Inches(0.36),
            Inches(0.46),
            sub,
            font_size=14,
            color=INK_MUTED,
        )
        if idx < 2:
            add_arrow(
                slide,
                fxs[idx] + fw + Inches(0.06),
                fy + fh / 2,
                fxs[idx + 1] - Inches(0.06),
                fy + fh / 2,
                width_pt=2.4,
            )

    # Middle 3 detail cards
    cw = Inches(3.72)
    ch = Inches(2.26)
    cgap = Inches(0.336)
    cy = Inches(3.78)
    for idx, (badge, title, sub) in enumerate(cards):
        cx = MARGIN_X + idx * (cw + cgap)
        add_rect(slide, cx, cy, cw, ch, fill=SURFACE_WHITE, border=BORDER_LIGHT)
        add_badge(
            slide,
            cx + Inches(0.20),
            cy + Inches(0.20),
            Inches(fit_badge_width(badge, min_inches=1.5)),
            Inches(0.32),
            badge,
            fill=ACCENT_TINT,
            text_color=ACCENT,
            font_size=14,
        )
        add_textbox(
            slide,
            cx + Inches(0.20),
            cy + Inches(0.64),
            cw - Inches(0.40),
            Inches(0.56),
            title,
            font_size=19,
            bold=True,
            color=INK_DARK,
            valign=MSO_ANCHOR.MIDDLE,
        )
        add_textbox(
            slide,
            cx + Inches(0.20),
            cy + Inches(1.24),
            cw - Inches(0.40),
            Inches(0.86),
            sub,
            font_size=15,
            color=INK_MUTED,
        )

    # Bottom 7-stage progress breadcrumb bar
    bw = Inches(1.56)
    bh = Inches(0.58)
    bgap = Inches(0.152)
    by = Inches(6.38)
    for i, (s_num, s_name) in enumerate(PIPELINE_STAGE_NAMES):
        bx = MARGIN_X + i * (bw + bgap)
        is_curr = i == stage_idx
        is_done = i < stage_idx
        fill = ACCENT if is_curr else (ACCENT_TINT if is_done else SURFACE_WHITE)
        border = ACCENT if (is_curr or is_done) else BORDER_LIGHT
        tcolor = WHITE if is_curr else (ACCENT_DARK if is_done else INK_MUTED)
        pill = add_rect(slide, bx, by, bw, bh, fill=fill, border=border, border_pt=1.5 if is_curr else 1.0)
        add_card_text(
            pill,
            f"{s_num} · {s_name}",
            title_size=14,
            title_color=tcolor,
        )

    set_notes(slide, notes)


def build_pipeline_stage_slides(prs: Presentation) -> None:
    """Slides 8-14: One focused slide per pipeline stage (01..07)."""
    stages_spec = [
        dict(
            stage_idx=0,
            headline="Firecrawl descubre portadas y extrae noticias",
            input_title="14 medios web",
            input_sub="50 URLs configuradas en data/url.txt",
            proc_title="Scraping en 2 fases",
            proc_sub="Descubrimiento de enlaces + extracción",
            output_title="Markdown + YAML",
            output_sub="Artículos guardados en ingest/files/",
            cards=[
                ("FASE 1 · LINKS", "Filtro editorial", "Conserva noticias y descarta menús, tags o páginas legales"),
                ("FASE 2 · TEXTO", "Contenido principal", "Extrae el cuerpo editorial y limpia avisos de cookies"),
                ("CONTROL", "Sin re-descargas", "Registro seen_urls y estado diario para no repetir URLs"),
            ],
            notes="Etapa 01 (Firecrawl v2): lee las 50 URLs de 14 medios, filtra enlaces editoriales y descarga cada noticia limpia en Markdown con metadatos YAML.",
        ),
        dict(
            stage_idx=1,
            headline="Kafka desacopla descarga y limpieza en streaming",
            input_title="Eventos brutos",
            input_sub="Archivos .md recién descargados",
            proc_title="Broker KRaft (3.9.0)",
            proc_sub="Topics raw.articles y cleaned.articles",
            output_title="Flujo continuo",
            output_sub="Consumidor procesa sin bloquear scraping",
            cards=[
                ("ARQUITECTURA", "Modo KRaft", "Gestiona metadatos sin necesitar contenedor ZooKeeper"),
                ("RESILIENCIA", "Cola desacoplada", "Absorbe picos de descarga sin frenar ni perder eventos"),
                ("FIABILIDAD", "Commit manual", "Solo confirma el mensaje tras guardar el resultado limpio"),
            ],
            notes="Etapa 02 (Kafka KRaft): separa la descarga del procesado mediante topics raw.articles y cleaned.articles con confirmación manual tras escribir.",
        ),
        dict(
            stage_idx=2,
            headline="Prefect orquesta ejecuciones automáticas y reintentos",
            input_title="Agenda diaria",
            input_sub="Cron 10:00 y 17:00 (Europe/Madrid)",
            proc_title="Flujo de 6 tareas",
            proc_sub="egia-daily-news-pipeline en Prefect 3",
            output_title="Lotes trazables",
            output_sub="Historial, métricas y modo manual",
            cards=[
                ("PLANIFICACIÓN", "2 veces al día", "Actualización automática mañana y tarde más ejecución bajo demanda"),
                ("TOLERANCIA", "Reintentos por tarea", "Si un paso falla puntualmente, reintenta sin tumbar todo"),
                ("CIERRE", "Reconciliación", "Comprueba que ningún archivo pendiente se quede sin limpiar"),
            ],
            notes="Etapa 03 (Prefect 3): orquesta las 6 tareas del flujo diario a las 10:00 y 17:00 con reintentos automáticos y reconciliación idempotente.",
        ),
        dict(
            stage_idx=3,
            headline="Polars depura el texto y deduplica noticias",
            input_title="Markdown limpio",
            input_sub="Artículos en ingest/files/cleaned/",
            proc_title="LazyFrame Polars",
            proc_sub="Normalización, tipado y deduplicación",
            output_title="articles.parquet",
            output_sub="Tabla compacta comprimida en zstd",
            cards=[
                ("LIMPIEZA", "Cero ruido web", "Elimina enlaces rotos, pies repetitivos y cabeceras de portada"),
                ("DEDUPLICACIÓN", "Reglas estrictas", "Filtra artículos cortos y elimina duplicados por ID y titular"),
                ("RENDIMIENTO", "Tabla tipada rápida", "Genera resumen por medio y tema en pocos segundos"),
            ],
            notes="Etapa 04 (Limpieza + Polars): limpia el Markdown para RAG, tipa columnas, deduplica noticias y exporta articles.parquet comprimido en zstd.",
        ),
        dict(
            stage_idx=4,
            headline="PostgreSQL persiste el corpus relacional sin duplicados",
            input_title="articles.parquet",
            input_sub="Corpus diario normalizado y tipado",
            proc_title="COPY + Upsert",
            proc_sub="Carga atómica hacia nodo Kibana (:5432)",
            output_title="10 tablas al día",
            output_sub="+9.000 artículos y auditoría de lotes",
            cards=[
                ("MODELO", "Catálogos y N:M", "Relaciona noticias con 14 medios, 7 temas, autores y etiquetas"),
                ("INTEGRIDAD", "Sin duplicados", "Si una noticia reaparece en portada actualiza la existente"),
                ("BÚSQUEDA", "Índice léxico (GIN)", "Soporta consulta exacta en español y métricas del portal"),
            ],
            notes="Etapa 05 (PostgreSQL 16): persiste el corpus en 10 tablas en el nodo Kibana con carga atómica sin duplicados y registro en pipeline_runs.",
        ),
        dict(
            stage_idx=5,
            headline="Chunking divide artículos en fragmentos con contexto",
            input_title="Texto completo",
            input_sub="Cuerpo limpio + titular de cada noticia",
            proc_title="Corte jerárquico",
            proc_sub="Cabeceras, párrafos y solape controlado",
            output_title="+21.000 chunks",
            output_sub="Unidades manejables listas para vectorizar",
            cards=[
                ("TAMAÑO", "Máx. 300 palabras", "Mantiene fragmentos precisos para no diluir el significado"),
                ("CONTINUIDAD", "45 palabras solape", "Evita cortar frases o ideas clave entre dos fragmentos"),
                ("CONTEXTO", "Prefijo de titular", "Cada chunk incluye su titular antes de generar el vector"),
            ],
            notes="Etapa 06 (Chunking): divide cada noticia en fragmentos de hasta 300 palabras con 45 de solape y prefijo de titular para conservar contexto.",
        ),
        dict(
            stage_idx=6,
            headline="Embeddings y Elasticsearch habilitan búsqueda semántica",
            input_title="+21.000 chunks",
            input_sub="Fragmentos contextualizados en lotes de 32",
            proc_title="vLLM + Indexado ES",
            proc_sub="Vectores 1024d e índice HNSW en 3 nodos",
            output_title="Búsqueda en ms",
            output_sub="Base lista para los modelos y el portal",
            cards=[
                ("VECTORIZACIÓN", "Servicio vLLM", "El modelo de embeddings transforma cada fragmento en 1024 dims"),
                ("CLÚSTER ES", "3 nodos HNSW", "Indexa con similitud coseno y seguridad TLS dedicada"),
                ("RELEVO", "Todo conectado", "A partir de aquí entran modelos vLLM, evaluación y demo"),
            ],
            notes="Etapa 07 (Embeddings + ES): vectoriza los chunks por lotes en vLLM e indexa en el clúster Elasticsearch de 3 nodos (+21.000 chunks). Cierre y paso a los compañeros.",
        ),
    ]
    for spec in stages_spec:
        build_pipeline_stage_slide(prs, **spec)


def build_presentation() -> Presentation:
    """Assemble the 14 slides of the user's part of the egIA deck."""
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    build_title_slide(prs)
    build_slide_2_project_overview(prs)
    build_section_divider(
        prs,
        "BLOQUE TÉCNICO",
        "Arquitectura técnica: infraestructura, datos y pipeline",
        "Nodos, Docker Compose y PostgreSQL 16",
        "Pipeline de 7 etapas paso a paso",
        "Pasamos ahora a la arquitectura técnica: nodos, Docker Compose, PostgreSQL 16 y el recorrido detallado por las 7 etapas del pipeline.",
    )
    build_slide_4_global_arch(prs)
    build_slide_5_docker(prs)
    build_slide_6_postgres(prs)
    build_slide_8_pipeline_overview(prs)
    build_pipeline_stage_slides(prs)

    return prs


def main() -> None:
    prs = build_presentation()
    prs.save(str(OUTPUT_PATH))
    print(f"Generated {OUTPUT_PATH} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    main()

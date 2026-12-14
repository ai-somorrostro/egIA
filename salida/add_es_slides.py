"""Append 5 Elasticsearch/Kibana/Logstash slides to the current 14-slide deck.

The checked-in build_deck.py is stale: it does not reproduce the current deck
(which contains manual edits and the detailed 01-07 pipeline slides). This
script loads the real deck and appends slides instead of regenerating it.

Run:
    /home/ibaib/venv/bin/python salida/add_es_slides.py /tmp/opencode/presentation-es.pptx
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pptx import Presentation  # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # noqa: E402
from pptx.util import Inches  # noqa: E402

from build_deck import (  # noqa: E402
    ACCENT,
    ACCENT_DARK,
    ACCENT_TINT,
    BORDER_LIGHT,
    CONTENT_W,
    FONT_MONO,
    INK_DARK,
    INK_MUTED,
    MARGIN_X,
    SURFACE_MUTED,
    SURFACE_WHITE,
    WHITE,
    add_arrow,
    add_badge,
    add_card_text,
    add_rect,
    add_slide_header,
    add_textbox,
    fit_badge_width,
    set_notes,
    set_slide_background,
)

SOURCE = ROOT / "presentation.pptx"


def slide_14_es_bootstrap(prs: Presentation) -> None:
    """Slide 14: First Elasticsearch node plus Kibana as the cluster bootstrap."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide)
    add_slide_header(slide, "ELASTICSEARCH · SETUP", "Primer nodo y Kibana arrancan el clúster")

    cw = Inches(5.72)
    ch = Inches(2.80)
    cy = Inches(2.05)
    x1 = MARGIN_X
    x2 = MARGIN_X + cw + Inches(0.39)

    add_rect(slide, x1, cy, cw, ch, fill=SURFACE_WHITE, border=ACCENT, border_pt=1.5)
    add_badge(slide, x1 + Inches(0.25), cy + Inches(0.22), Inches(2.60), Inches(0.36), "NODO 1 · BOOTSTRAP", fill=ACCENT, text_color=WHITE)
    add_textbox(slide, x1 + Inches(0.25), cy + Inches(0.72), cw - Inches(0.50), Inches(0.42), "cluster.name: egia", font_size=20, bold=True, font_name=FONT_MONO)
    boot_lines = [
        "xpack.security.enabled: true",
        "xpack.security.enrollment.enabled: true",
        "certs: http.p12 + transport.p12",
        "cluster.initial_master_nodes solo en el arranque inicial",
    ]
    add_textbox(
        slide,
        x1 + Inches(0.25),
        cy + Inches(1.30),
        cw - Inches(0.50),
        Inches(1.30),
        "\n".join(boot_lines),
        font_size=15,
        font_name=FONT_MONO,
        color=INK_MUTED,
    )

    add_rect(slide, x2, cy, cw, ch, fill=ACCENT_TINT, border=ACCENT, border_pt=1.5)
    add_badge(slide, x2 + Inches(0.25), cy + Inches(0.22), Inches(2.60), Inches(0.36), "KIBANA · host kibana", fill=ACCENT_DARK, text_color=WHITE)
    add_textbox(slide, x2 + Inches(0.25), cy + Inches(0.72), cw - Inches(0.50), Inches(0.42), "Interfaz en :5601", font_size=20, bold=True)
    kibana_lines = [
        "Arranca cuando el nodo 1 ya está disponible",
        "Conecta por HTTPS al puerto 9200 del nodo",
        "Mismo host que PostgreSQL del proyecto (:5432)",
        "Asignar IP para acceso remoto al servidor web",
        "Consulta el índice de chunks para exploración",
    ]
    add_textbox(
        slide,
        x2 + Inches(0.25),
        cy + Inches(1.30),
        cw - Inches(0.50),
        Inches(1.48),
        "\n".join(kibana_lines),
        font_size=15,
        color=INK_MUTED,
    )

    add_arrow(slide, x1 + cw + Inches(0.04), cy + ch / 2, x2 - Inches(0.04), cy + ch / 2, width_pt=2.5)

    ports = [("9200", "HTTPS · API ES"), ("9300", "Transporte entre nodos"), ("5601", "Interfaz Kibana")]
    pw = Inches(3.72)
    pgap = Inches(0.335)
    py = Inches(5.20)
    ph = Inches(1.22)
    for idx, (num, desc) in enumerate(ports):
        card = add_rect(slide, MARGIN_X + idx * (pw + pgap), py, pw, ph, fill=SURFACE_WHITE, border=BORDER_LIGHT)
        add_card_text(card, num, desc, title_size=24, sub_size=15, title_color=ACCENT, sub_color=INK_MUTED)

    add_textbox(
        slide,
        MARGIN_X,
        Inches(6.58),
        CONTENT_W,
        Inches(0.42),
        "Seguridad y TLS activados desde el primer arranque (Elasticsearch 9.5.5).",
        font_size=14,
        color=INK_MUTED,
        margin_lr=0.0,
    )

    set_notes(
        slide,
        "El clúster egia se formó empezando por un solo nodo, node-1, con cluster.name egia y seguridad/TLS activados por defecto en Elasticsearch 9.5.5: xpack.security.enabled y enrollment.enabled a true, con certificados http.p12 y transport.p12.\n"
        "Kibana se despliega en el host kibana, el mismo que PostgreSQL del proyecto, y conecta con el nodo por HTTPS en el puerto 9200; la interfaz se sirve en 5601. Hay que asignarle una IP al servidor web para poder acceder a Kibana desde una máquina remota. cluster.initial_master_nodes se usa solo en este bootstrap inicial y se deja de aplicar una vez formado el clúster.",
    )


def slide_15_es_enrollment(prs: Presentation) -> None:
    """Slide 15: Enrollment-token joins node-2 and node-3; all nodes share roles."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide)
    add_slide_header(slide, "ELASTICSEARCH · CLÚSTER", "Enrollment-token incorpora node-2 y node-3")

    steps = [
        ("1 · node-1", "Genera el token", "elasticsearch-create-\nenrollment-token -s node"),
        ("2 · TOKEN", "Se copia a los nuevos nodos", "Arranque con\n--enrollment-token"),
        ("3 · node-2 / node-3", "Se unen al clúster", "TLS automático entre nodos\ndiscovery.seed_hosts :9300"),
    ]
    w = Inches(3.72)
    h = Inches(2.02)
    gap = Inches(0.335)
    y = Inches(2.02)
    xs = [MARGIN_X + i * (w + gap) for i in range(3)]
    for idx, (tag, title, sub) in enumerate(steps):
        add_rect(slide, xs[idx], y, w, h, fill=ACCENT_TINT if idx == 1 else SURFACE_WHITE, border=ACCENT if idx == 1 else BORDER_LIGHT, border_pt=1.5 if idx == 1 else 1.0)
        add_badge(slide, xs[idx] + Inches(0.20), y + Inches(0.18), w - Inches(0.40), Inches(0.36), tag, fill=ACCENT if idx == 1 else SURFACE_MUTED, text_color=WHITE if idx == 1 else ACCENT)
        add_textbox(slide, xs[idx] + Inches(0.20), y + Inches(0.66), w - Inches(0.40), Inches(0.74), title, font_size=19, bold=True, align=PP_ALIGN.CENTER)
        add_textbox(slide, xs[idx] + Inches(0.20), y + Inches(1.42), w - Inches(0.40), Inches(0.56), sub, font_size=14, font_name=FONT_MONO, color=INK_MUTED, align=PP_ALIGN.CENTER)
        if idx < 2:
            add_arrow(slide, xs[idx] + w + Inches(0.04), y + h / 2, xs[idx + 1] - Inches(0.04), y + h / 2, width_pt=2.4)

    add_rect(slide, MARGIN_X, Inches(4.40), CONTENT_W, Inches(2.18), fill=SURFACE_WHITE, border=ACCENT, border_pt=1.5)
    add_textbox(slide, MARGIN_X + Inches(0.25), Inches(4.58), Inches(11.3), Inches(0.38), "ROLES IDÉNTICOS EN LOS 3 NODOS", font_size=15, bold=True, color=ACCENT)
    roles = ["master", "data", "ingest", "transform", "remote_cluster_client"]
    x = MARGIN_X + Inches(0.25)
    for role in roles:
        badge_w = fit_badge_width(role, min_inches=1.25, font_size=14)
        add_badge(slide, x, Inches(5.08), Inches(badge_w), Inches(0.42), role, fill=ACCENT_TINT, text_color=ACCENT, font_size=14)
        x += Inches(badge_w) + Inches(0.18)
    add_textbox(
        slide,
        MARGIN_X + Inches(0.25),
        Inches(5.78),
        Inches(11.25),
        Inches(0.60),
        "Los 3 nodos son master-eligible y almacenan datos: no hay nodos dedicados y las réplicas se reparten entre ellos.",
        font_size=16,
        color=INK_MUTED,
    )

    set_notes(
        slide,
        "El token de enrollment se generó en node-1 con elasticsearch-create-enrollment-token -s node y se introdujo al arrancar node-2 y node-3, que heredan la configuración de seguridad y los certificados de transporte de la CA del clúster. Los tres comparten cluster.name egia y se descubren por 9300 mediante discovery.seed_hosts.\n"
        "Las plantillas storage/elastic/cluster/node-*.yml fijan los mismos cinco roles en los tres nodos: master, data, ingest, transform y remote_cluster_client. No hay nodos separados por función, así que cualquier nodo puede ser master y guardar datos; las réplicas se distribuyen entre los tres.",
    )


def slide_16_es_index(prs: Presentation) -> None:
    """Slide 16: What the egia-articles-chunks mapping stores and how it is searched."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide)
    add_slide_header(slide, "ELASTICSEARCH · ÍNDICE", "Un índice guarda texto, metadata y vectores")

    add_badge(
        slide,
        MARGIN_X,
        Inches(1.92),
        Inches(fit_badge_width("egia-articles-chunks", min_inches=3.0)),
        Inches(0.36),
        "egia-articles-chunks",
        fill=ACCENT_DARK,
        text_color=WHITE,
        font_size=14,
        font_name=FONT_MONO,
    )

    cw = Inches(3.72)
    ch = Inches(2.55)
    cy = Inches(2.42)
    xs = [MARGIN_X + i * (cw + Inches(0.335)) for i in range(3)]

    add_rect(slide, xs[0], cy, cw, ch, fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_badge(slide, xs[0] + Inches(0.20), cy + Inches(0.18), Inches(2.05), Inches(0.34), "TEXTO", fill=ACCENT_TINT, text_color=ACCENT)
    add_textbox(
        slide,
        xs[0] + Inches(0.20),
        cy + Inches(0.70),
        cw - Inches(0.40),
        Inches(1.70),
        "chunk_text · text, analyzer spanish\ntitle · text + raw (keyword)\nname · text + keyword",
        font_size=15,
        color=INK_DARK,
    )

    add_rect(slide, xs[1], cy, cw, ch, fill=ACCENT_TINT, border=ACCENT, border_pt=1.5)
    add_badge(slide, xs[1] + Inches(0.20), cy + Inches(0.18), Inches(2.05), Inches(0.34), "VECTOR kNN", fill=ACCENT, text_color=WHITE)
    add_textbox(
        slide,
        xs[1] + Inches(0.20),
        cy + Inches(0.70),
        cw - Inches(0.40),
        Inches(1.70),
        "embedding · dense_vector\ndims 1024 · index true\nsimilarity cosine\nHNSW: m 16 · ef_construction 100\nembedding_model / embedding_version",
        font_size=14,
        color=INK_DARK,
    )

    add_rect(slide, xs[2], cy, cw, ch, fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_badge(slide, xs[2] + Inches(0.20), cy + Inches(0.18), Inches(2.05), Inches(0.34), "METADATOS", fill=ACCENT_TINT, text_color=ACCENT)
    add_textbox(
        slide,
        xs[2] + Inches(0.20),
        cy + Inches(0.70),
        cw - Inches(0.40),
        Inches(1.70),
        "article_id · chunk_id · media\nsection · topic · url · source_path\npublished_at · indexed_at\nword_count · char_count · chunk_index",
        font_size=15,
        color=INK_DARK,
    )

    add_rect(slide, MARGIN_X, Inches(5.16), CONTENT_W, Inches(1.12), fill=SURFACE_MUTED, border=BORDER_LIGHT)
    add_textbox(
        slide,
        MARGIN_X + Inches(0.20),
        Inches(5.26),
        Inches(11.4),
        Inches(0.92),
        '"embedding": { "type": "dense_vector", "dims": 1024, "index": true,\n'
        '              "similarity": "cosine", "index_options": { "type": "hnsw",\n'
        '              "m": 16, "ef_construction": 100 } }',
        font_size=14,
        font_name=FONT_MONO,
        color=INK_DARK,
        margin_lr=0.0,
    )
    add_textbox(
        slide,
        MARGIN_X,
        Inches(6.42),
        CONTENT_W,
        Inches(0.55),
        "Estado: draft · El _meta pide confirmar EMBEDDING_DIMS y EMBEDDING_MODEL_VERSION con el modelo local antes de crear el índice.",
        font_size=14,
        color=INK_MUTED,
        margin_lr=0.0,
    )

    set_notes(
        slide,
        "El índice egia-articles-chunks guarda cada chunk con su texto analizado en español y un dense_vector de 1024 dimensiones indexado con similitud coseno y HNSW (m 16, ef_construction 100). Junto al vector viajan article_id, chunk_id, chunk_index, media, section, topic, url, source_path, fechas y recuentos de palabras y caracteres.\n"
        "Honestidad: el mapping está marcado como draft y su _meta pide confirmar EMBEDDING_DIMS y EMBEDDING_MODEL_VERSION cuando se fije el modelo local en clusteregia. Los 1024 dims son los que ya usa la consulta kNN de la API.",
    )


def slide_17_kibana_visualizations(prs: Presentation) -> None:
    """Slide 17: Kibana visualizations for data intake and machine health."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide)
    add_slide_header(slide, "KIBANA · VISUALIZACIONES", "Kibana vigila la ingesta y las máquinas")

    cw = Inches(5.72)
    ch = Inches(3.46)
    cy = Inches(2.05)
    x1 = MARGIN_X
    x2 = MARGIN_X + cw + Inches(0.39)
    badge_w = Inches(3.95)

    add_rect(slide, x1, cy, cw, ch, fill=SURFACE_WHITE, border=ACCENT, border_pt=1.5)
    add_badge(slide, x1 + Inches(0.25), cy + Inches(0.22), badge_w, Inches(0.36), "VISUALIZACIÓN NOTICIERA", fill=ACCENT, text_color=WHITE)
    add_textbox(slide, x1 + Inches(0.25), cy + Inches(0.76), cw - Inches(0.50), Inches(0.50), "Ingesta de datos", font_size=23, bold=True)
    add_textbox(
        slide,
        x1 + Inches(0.25),
        cy + Inches(1.42),
        cw - Inches(0.50),
        Inches(1.80),
        "Volumen de artículos y chunks que entran al índice\n"
        "Evolución temporal de la ingesta por medio\n"
        "Data view: egia-articles-chunks*\n"
        "Permite ver caídas del pipeline de datos",
        font_size=16,
        color=INK_MUTED,
    )

    add_rect(slide, x2, cy, cw, ch, fill=ACCENT_TINT, border=ACCENT, border_pt=1.5)
    add_badge(slide, x2 + Inches(0.25), cy + Inches(0.22), badge_w, Inches(0.36), "MONITORIZACIÓN DE MÁQUINAS", fill=ACCENT_DARK, text_color=WHITE)
    add_textbox(slide, x2 + Inches(0.25), cy + Inches(0.76), cw - Inches(0.50), Inches(0.50), "Salud de los 3 nodos", font_size=23, bold=True)
    add_textbox(
        slide,
        x2 + Inches(0.25),
        cy + Inches(1.42),
        cw - Inches(0.50),
        Inches(1.80),
        "CPU · RAM · Disco de node-1, node-2 y node-3\n"
        "Visión continua del clúster egia\n"
        "Anticipa saturación antes de afectar a las consultas\n"
        "Complementa la health check del clúster",
        font_size=16,
        color=INK_MUTED,
    )

    add_rect(slide, MARGIN_X, Inches(5.70), CONTENT_W, Inches(1.10), fill=ACCENT_TINT, border=ACCENT, border_pt=1.5)
    add_badge(slide, MARGIN_X + Inches(0.25), Inches(5.92), Inches(2.10), Inches(0.36), "METRICBEAT", fill=ACCENT, text_color=WHITE)
    add_textbox(
        slide,
        MARGIN_X + Inches(2.55),
        Inches(5.86),
        Inches(8.90),
        Inches(0.80),
        "Un agente Metricbeat en cada máquina\nEnvía métricas a los 3 nodos de Elasticsearch",
        font_size=16,
        color=INK_DARK,
    )

    set_notes(
        slide,
        "Tenemos dos visualizaciones en Kibana. La visualización noticiera monitoriza la ingesta de datos: cuántos artículos y chunks llegan al índice y cómo evoluciona esa entrada, para detectar caídas del pipeline. Trabaja sobre la data view egia-articles-chunks*.\n"
        "La otra da soporte a la monitorización de las máquinas donde corre todo: CPU, memoria RAM y disco de node-1, node-2 y node-3, de modo que se vea si el clúster está saturado antes de que afecte a las consultas de la API. Hay un agente Metricbeat en cada máquina y todos envían la información a los 3 nodos de Elasticsearch (output.elasticsearch.hosts en storage/elastic/metricbeat/metricbeat.yml).",
    )


def slide_18_logstash(prs: Presentation) -> None:
    """Slide 18: Logstash persists chatbot questions into Elasticsearch."""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_background(slide)
    add_slide_header(slide, "LOGSTASH · TRAZABILIDAD", "Logstash guarda las preguntas del chatbot")

    flow = [
        ("1 · PREGUNTA", "Portal web (/)"),
        ("2 · FASTAPI", "POST /api/v1/query"),
        ("3 · BACKGROUND", "HTTP POST :5050"),
        ("4 · LOGSTASH", "Evento JSON"),
    ]
    w = Inches(2.58)
    h = Inches(1.66)
    gap = Inches(0.50)
    y = Inches(2.06)
    xs = [MARGIN_X + i * (w + gap) for i in range(4)]
    for idx, (tag, title) in enumerate(flow):
        is_last = idx == 3
        add_rect(slide, xs[idx], y, w, h, fill=ACCENT_TINT if is_last else SURFACE_WHITE, border=ACCENT if is_last else BORDER_LIGHT, border_pt=1.5 if is_last else 1.0)
        add_badge(slide, xs[idx] + Inches(0.16), y + Inches(0.18), w - Inches(0.32), Inches(0.36), tag, fill=ACCENT if is_last else SURFACE_MUTED, text_color=WHITE if is_last else ACCENT)
        add_textbox(slide, xs[idx] + Inches(0.16), y + Inches(0.72), w - Inches(0.32), Inches(0.70), title, font_size=17, bold=True, font_name=FONT_MONO, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        if idx < 3:
            add_arrow(slide, xs[idx] + w + Inches(0.04), y + h / 2, xs[idx + 1] - Inches(0.04), y + h / 2, width_pt=2.3)

    add_arrow(slide, xs[3] + w / 2, y + h + Inches(0.04), xs[3] + w / 2, Inches(4.16), width_pt=2.3)
    idx_box = add_rect(slide, MARGIN_X, Inches(4.22), CONTENT_W, Inches(1.02), fill=ACCENT, border=None)
    add_card_text(
        idx_box,
        "ÍNDICE EN ELASTICSEARCH",
        "egia-chatbot-logs-2026.12.11",
        title_size=15,
        sub_size=22,
        title_color=ACCENT_TINT,
        sub_color=WHITE,
        sub_font=FONT_MONO,
    )

    cw = Inches(5.72)
    cy = Inches(5.52)
    add_rect(slide, MARGIN_X, cy, cw, Inches(1.55), fill=SURFACE_WHITE, border=BORDER_LIGHT)
    add_textbox(slide, MARGIN_X + Inches(0.22), cy + Inches(0.14), cw - Inches(0.44), Inches(0.34), "QUÉ SE ENVÍA", font_size=14, bold=True, color=ACCENT)
    add_textbox(slide, MARGIN_X + Inches(0.22), cy + Inches(0.52), cw - Inches(0.44), Inches(0.58), 'Payload de la pregunta + "source": "egia-api"', font_size=15, color=INK_DARK)

    x2 = MARGIN_X + cw + Inches(0.39)
    add_rect(slide, x2, cy, cw, Inches(1.55), fill=SURFACE_MUTED, border=BORDER_LIGHT)
    add_textbox(slide, x2 + Inches(0.22), cy + Inches(0.14), cw - Inches(0.44), Inches(0.34), "NO BLOQUEA LA RESPUESTA", font_size=14, bold=True, color=ACCENT)
    add_textbox(slide, x2 + Inches(0.22), cy + Inches(0.52), cw - Inches(0.44), Inches(0.58), "Background task · timeout 2 s · fallo = warning", font_size=15, color=INK_DARK)
    add_textbox(slide, x2 + Inches(0.22), cy + Inches(1.12), cw - Inches(0.44), Inches(0.34), "Última pregunta en el dashboard de máquinas", font_size=14, color=ACCENT)

    set_notes(
        slide,
        "El endpoint POST /api/v1/query registra cada pregunta como tarea en segundo plano: _send_question_to_logstash hace un POST HTTP a LOGSTASH_URL (por defecto http://192.168.136.210:5050) con el payload de la consulta más el campo source=egia-api.\n"
        "Logstash procesa ese evento y lo persiste en el índice de Elasticsearch egia-chatbot-logs-2026.12.11. El envío tiene un timeout de 2 segundos y cualquier fallo solo genera un warning: la respuesta al usuario y el flujo RAG no se bloquean. Es trazabilidad de preguntas, no una caché de respuestas RAG. La última pregunta se puede ver en el dashboard de monitorización de máquinas de Kibana.",
    )


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else SOURCE
    src = Path(sys.argv[2]) if len(sys.argv) > 2 else SOURCE
    prs = Presentation(str(src))
    if len(prs.slides) != 14:
        raise RuntimeError(f"Expected 14 existing slides from develop, found {len(prs.slides)}; refusing to append")
    slide_14_es_bootstrap(prs)
    slide_15_es_enrollment(prs)
    slide_16_es_index(prs)
    slide_17_kibana_visualizations(prs)
    slide_18_logstash(prs)
    prs.save(str(out))
    print(f"Saved {out} ({len(prs.slides)} slides)")


if __name__ == "__main__":
    main()

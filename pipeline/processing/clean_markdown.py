"""RAG-focused Markdown cleaner for scraped egIA news articles and general Markdown.

Reads Markdown files (with or without YAML frontmatter, LF or CRLF), strips
navigation menus, cookie/privacy walls (both outlet-specific and generic CMP
notices), clickable promo/video cards, raw image/CDN URLs, inline/reference/
autolink URLs, share buttons, comment widgets, video-player chrome, and
trailing related-news/tag blocks, filters out 404/legal/boilerplate pages, and
writes clean editorial Markdown + preserved YAML metadata ready for RAG chunking.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT_DIR = PROJECT_ROOT / "ingest" / "files"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "ingest" / "files" / "cleaned"

_IGNORED_SUBDIRS = frozenset({"runs", "cleaned", "processed"})

# Balanced 1-level parentheses inside URLs (handles e.g. Wikipedia links)
_URL_CHAR = r"(?:\([^)\s]*\)|[^()\s])"
_HTTP_URL_PATTERN = rf"https?://{_URL_CHAR}+"

# Inline/trailing cookie & privacy walls (defense-in-depth for both start and end of body)
_PRIVACY_BLOCK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"En Atresmedia, nos preocupamos por tu privacidad.*?Aceptar y continuar\s*", re.S),
    re.compile(r"CONECTA5 TELECINCO S\.A\.U: Información sobre el uso de Cookies.*?Aceptar y Continuar\s*", re.S),
    re.compile(r"!\[Logo\]\(https://www\.publico\.es/bundles/appcms/images/logo/logo\.png\).*?Acepta y navega gratis\s*", re.S),
    re.compile(r"Configura tu navegación.*?Aceptar y continuar\s*", re.S),
    re.compile(r"!\[Logo\]\(https://e\d+-elmundo\.uecdn\.es/em/didomi/[^)]+\).*?ConfigurationAccept\s*", re.S),
    re.compile(r"With your agreement, we and \[our \d+ partners\].*?Learn More →Disagree and closeAgree and close\s*", re.S),
    re.compile(r"#{1,6}\s*Choose how to navigate on elDiario\.es.*?Learn More →Accept cookies\s*", re.S),
    re.compile(r"!\[EL PAÍS\]\([^)]+\)\s*It offers the following browsing modes.*?(?:Accept and continue|Aceptar y continuar|Reject and subscribe)\s*", re.S),
    re.compile(r"\*\*Nosotros y nuestros socios hacemos el siguiente tratamiento de datos:\*\*.*?\[Ver \d+ socios\]\([^)]+\)", re.S),
    re.compile(r"(?:Privacidad de Utiq|Consenthub).*?\[Ver \d+ socios\]\([^)]+\)", re.S),
)

# Generic CMP / cookie-banner signals used as fallback for unknown media outlets
_CMP_TERMS: tuple[str, ...] = (
    "cookies",
    "consentimiento",
    "consent",
    "interés legítimo",
    "legitimate interest",
    "nuestros socios",
    "our partners",
    "vendors",
    "proveedores",
    "aceptar y continuar",
    "accept and continue",
    "accept all",
    "aceptar todas",
    "reject all",
    "rechazar todo",
    "rechazar y pagar",
    "disagree and close",
    "agree and close",
    "configurar cookies",
    "manage options",
    "preferencias de cookies",
    "cookie policy",
    "política de cookies",
    "personalised advertising",
    "publicidad personalizada",
)
_CMP_ACTION_RE = re.compile(
    r"(?:aceptar y continuar|accept and continue|accept all|aceptar todas|"
    r"disagree and close|agree and close|accept cookies|rechazar y pagar|"
    r"configurar cookies|ver \d+ socios|view our \d+ partners|"
    r"interés legítimo|legitimate interest)",
    re.I,
)

# Standalone & reference markdown images: ![alt](url) and ![alt][ref]
_IMAGE_RE = re.compile(rf"!\[[^\]]*\]\({_URL_CHAR}+\)")
_REF_IMAGE_RE = re.compile(r"!\[[^\]]*\]\[[^\]]*\]")

# Reference link definitions: [ref]: https://example.com "title"
_REF_LINK_DEF_RE = re.compile(r"^\s*\[[^\]]+\]:\s*\S+.*$", re.M)

# Reference-style inline links: [text][ref] or [text][]
_REF_LINK_RE = re.compile(r"\[([^\[\]]+)\]\[[^\]]*\]")

# Autolinks: <https://...> or <mailto:...>
_AUTOLINK_RE = re.compile(r"<(?:https?://|mailto:)[^>\s]+>", re.I)

# Empty or non-editorial-action links (supports multiline labels)
_EMPTY_OR_ACTION_LINK_RE = re.compile(
    r"\[\s*\]\([^)]*\)|"
    r"\[(?:[^\[\]]|\n)*?\]\((?:javascript:|mailto:|whatsapp://|intent://)[^)]*\)",
    re.I,
)

# Standalone block-level link lines (e.g. promo headlines, video cards, nav links)
_STANDALONE_LINK_LINE_RE = re.compile(
    rf'^\s*\[(?:[^\[\]]|\n){{1,400}}\]\(https?://(?![^)]*/autor(?:es)?/){_URL_CHAR}+(?:\s+"[^"]*")?\)\s*$',
    re.M,
)

# Inline markdown links inside prose: [anchor text](url "optional title") -> anchor text
_INLINE_LINK_RE = re.compile(
    rf'\[([^\[\]]+)\]\(({_HTTP_URL_PATTERN}|{_URL_CHAR}+)(?:\s+"[^"]*")?\)'
)

# Line-level boilerplate patterns (matched against stripped line after stripping markdown emphasis/headings)
_NOISE_LINES_EXACT: frozenset[str] = frozenset(
    {
        "compartir",
        "compartir:",
        "compartir en x",
        "compartir en whatsapp",
        "compartir en facebook",
        "compartir en twitter",
        "desplegar redes sociales",
        "copiar enlace",
        "bluesky",
        "share article",
        "comentar",
        "escuchar",
        "escucha este artículo",
        "audio generado con ia",
        "guardar",
        "guardar en mi lista",
        "quitar de mi lista",
        "iniciar sesión",
        "inicia sesión",
        "regístrate",
        "suscríbete",
        "suscríbete para seguir leyendo",
        "lee sin límites",
        "accede sin límites",
        "regala esta noticia",
        "añádenos en google",
        "añadir el país en google",
        "añadir rtve en google",
        "seguir",
        "seguir al autor/a",
        "publicidad",
        "publicidade",
        "pódeche interesar",
        "máis actualidade",
        "cerrar publicidad",
        "cerrar",
        "cargando",
        "cargando...",
        "cargando resultados...",
        "publicador de contidos",
        "enlaces accesibilidad",
        "oculto",
        "cargar más",
        "mostrar comentarios",
        "guardarmostrar comentarios",
        "comentarios",
        "ver comentarios",
        "0 ver comentarios",
        "temas",
        "temas:",
        "etiquetas",
        "noticia",
        "directo",
        "última hora",
        "es noticia:",
        "he visto un error",
        "he visto un error ️",
        "reportar un error",
        "reporta un error",
        "únete a la conversación",
        "whatsapp",
        "whastapp",
        "facebook",
        "x",
        "twitter",
        "linkedin",
        "telegram",
        "threads",
        "newsletter",
        "más noticias",
        "noticias destacadas",
        "live",
        "copied",
        "facebook x email",
        "0 seconds of 0 seconds",
        "00:00",
        "bideoa hasi",
        "to view this video please enable javascript, and consider upgrading to a web browser that supports html5 videose abre en una pestaña nueva",
        "ir al inicio",
        "actualizar narración",
        "fijado",
        "publicaciones nuevas",
        "press shift question mark to access a list of keyboard shortcuts",
        "keyboard shortcuts",
        "keyboard shortcutsenableddisabled",
        "shortcuts open/close/ or ?",
        "play/pausespace",
        "increase volume↑",
        "decrease volume↓",
        "seek forward→",
        "seek backward←",
        "captions on/offc",
        "fullscreen/exit fullscreenf",
        "mute/unmutem",
        "decrease caption size-",
        "increase caption size+ or =",
        "seek %0-9",
    }
)

_NOISE_LINE_PREFIXES: tuple[str, ...] = (
    "tiempo de lectura:",
    "directo ",
    "elecciones",
    "hoy es noticia:",
    "prioriza eldiario.es",
    "añade eldiario.es",
    "elígenos como tu fuente preferida",
    "basado en hechos observados y verificados",
    "¿quieres guardar el contenido?",
    "inicia sesión para guardar",
    "ver 10 partidos más",
    "volver a la noticia",
    "comentarios:",
    "linkhttps://",
    "copiar enlace",
    "auto720p",
)

# Trailing section cutoffs
_TRAILING_CUTOFF_RE = re.compile(
    r"\n(?:"
    r"Comentarios de nuestros socias/os\b|"
    r"¿Quieres comentar\?|"
    r"Mostrar comentarios\b|"
    r"Comentarios\s*\n-{3,}|"
    r"###\s*\*\*\d+\*\*\s*Comentarios\b|"
    r"Iniciar sesión para participar\b|"
    r"Volver al inicio de los comentarios\b|"
    r"\d+\s+Ver comentarios\b|"
    r"Mis comentarios\s*\n|"
    r"Rellena tu \*\*nombre y apellido\*\*|"
    r"#{1,3}\s*Archivado En\b|"
    r"#{1,3}\s*Contido con Temática\b|"
    r"Conforme a los criterios de\b|"
    r"###\s*Más información sobre:|"
    r"\*\*Este contenido pertenece a una web o app ajena a RTVE\*\*|"
    r"¿Ya tienes una suscripción\?|"
    r"Esta funcionalidad es exclusiva para usuarios registrados|"
    r"\*\s+###\s+Temas:|"
    r"###\s+Lo último en\b|"
    r"###\s+Últimas noticias\b|"
    r"Cargar más\s*\n+(?=\s*(?:\[Home\]|Publicidad|$))"
    r")",
    re.I,
)

# Per-media top header noise stripped before main title/body
_MEDIA_HEADER_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "eitb": (
        re.compile(r"Hoy es noticia:.*?Iniciar sesión\s*", re.S),
    ),
    "diario_publico": (
        re.compile(r"^(?:\*\s+\[[^\]]+\]\(https://www\.publico\.es/[^)]+\)\s*)+", re.M),
    ),
    "rtve": (
        re.compile(r"Enlaces accesibilidad.*?(?:Saltar al pie de página\]\([^)]+\)|buscador/\)\s*)", re.S),
    ),
    "g24": (
        re.compile(r"(?:Cargando resultados\.\.\.\s*|Publicador de contidos\s*-+\s*)+", re.S),
    ),
}

# Link-only bullet line: "*   [Text](url)" or "1.  [Text](url)"
_LINK_ONLY_BULLET_RE = re.compile(rf"^\s*(?:[-*+]|\d+\.)\s+\[([^\]]+)\]\(({_URL_CHAR}+)\)\s*$")
_NON_PROSE_URL_HINT_RE = re.compile(
    r"/(?:tags?|temas?|autor(?:es)?|noticias|estaticos|accesibilidad|buscador|login|registro|suscripcion|hemeroteca)/",
    re.I,
)

# Non-editorial titles/URLs that should not enter the RAG corpus
_NON_EDITORIAL_TITLE_RE = re.compile(
    r"^(?:404\s+not\s+found|aviso\s+legal|pol[íi]tica\s+de\s+(?:privacidad|cookies)|"
    r"ciudadano20\b|las\s+mejores\s+viñetas\b|la\s+viñeta\s+de\b|"
    r"los\s+\d+\s+chollos\b|el\s+gran\s+chollo\s+de\s+black\s+friday\b|"
    r"último\s+día\s+de\s+black\s+friday\s+en\s+amazon\b|"
    r"raphael\s+inphinito\b|raphael:\s*mi\s+gran\s+lista\b)",
    re.I,
)
_NON_EDITORIAL_URL_RE = re.compile(
    r"(?:aviso-legal|politica-(?:de-)?privacidad|politica-(?:de-)?cookies|condiciones-generales|"
    r"/(?:ofertas-regalos|de-tiendas|podcast|uestudio|eventos)/|"
    r"las-mejores-vinetas|vineta-[a-z0-9-]+|los-\d+-chollos|ultimo-dia-de-black-friday)",
    re.I,
)
_NON_EDITORIAL_TAGS: frozenset[str] = frozenset(
    {"cine", "cultura", "deportes", "fútbol", "futbol", "música", "musica", "televisión", "television", "viñetas", "vinetas"}
)


def _normalize_for_compare(text: str) -> str:
    """Normalize text for duplicate title/subtitle detection."""
    cleaned = unicodedata.normalize("NFKC", text).lower()
    cleaned = re.sub(r"[^a-z0-9áéíóúüñ]+", " ", cleaned)
    return cleaned.strip()


def _split_frontmatter(raw_text: str) -> tuple[dict[str, Any], str]:
    """Split YAML frontmatter and Markdown body, handling LF and CRLF inputs."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    if normalized.startswith("---\n"):
        end_idx = normalized.find("\n---\n", 4)
        if end_idx != -1:
            fm_raw = normalized[4:end_idx]
            body = normalized[end_idx + 5 :]
            parsed = yaml.safe_load(fm_raw)
            return (parsed if isinstance(parsed, dict) else {}), body
    return {}, normalized


def _is_cookie_paragraph(para: str) -> bool:
    """Detect whether a paragraph looks like a CMP cookie consent notice."""
    low = para.lower()
    hits = sum(1 for term in _CMP_TERMS if term in low)
    return hits >= 3 and bool(_CMP_ACTION_RE.search(low))


def _strip_generic_cookie_edges(text: str) -> str:
    """Fallback heuristic to strip unrecognized CMP cookie blocks at start or end."""
    paragraphs = re.split(r"\n{2,}", text.strip())
    if not paragraphs:
        return text

    # Strip leading cookie paragraphs (at most first 8 blocks, keeping H1 if present)
    start = 0
    while start < len(paragraphs) and start < 8:
        p = paragraphs[start].strip()
        if p.startswith("# "):
            # Do not discard main title; check paragraphs right after it
            break
        if _is_cookie_paragraph(p):
            start += 1
        else:
            break

    end = len(paragraphs)
    while end > start and (len(paragraphs) - end) < 8:
        p = paragraphs[end - 1].strip()
        if _is_cookie_paragraph(p):
            end -= 1
        else:
            break

    return "\n\n".join(paragraphs[start:end])


def _strip_link_only_bullet_blocks(lines: list[str]) -> list[str]:
    """Drop navigation menus, breadcrumbs, tag clouds, and related-link bullet lists."""
    out: list[str] = []
    run: list[str] = []

    def _flush_run() -> None:
        if not run:
            return
        if len(run) == 1:
            m = _LINK_ONLY_BULLET_RE.match(run[0])
            if m and not _NON_PROSE_URL_HINT_RE.search(m.group(2)):
                out.append(run[0])
        run.clear()

    for line in lines:
        if _LINK_ONLY_BULLET_RE.match(line):
            run.append(line)
        elif not line.strip() and run:
            continue
        else:
            _flush_run()
            out.append(line)

    _flush_run()
    return out


def _strip_inline_related_blocks(text: str) -> str:
    """Remove inline 'Más Noticias' / 'Te puede interesar' link-card sections."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped.lower() in ("más noticias", "te puede interesar", "noticias relacionadas") and (
            i + 1 < len(lines) and re.match(r"^-{3,}$", lines[i + 1].strip())
        ):
            i += 2
            while i < len(lines) and (not lines[i].strip() or lines[i].lstrip().startswith("*")):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def _is_bare_ui_counter(lines: list[str], idx: int) -> bool:
    """Return True if a standalone 1-4 digit line sits next to share/comment UI cues."""
    stripped = lines[idx].strip()
    if not re.fullmatch(r"\d{1,4}", stripped):
        return False
    window = " ".join(lines[max(0, idx - 3) : min(len(lines), idx + 4)]).lower()
    return any(
        cue in window
        for cue in (
            "seguir al autor",
            "ir a los comentarios",
            "share article",
            "regala esta noticia",
            "añádenos en google",
            "actualizado",
            "compartir",
        )
    )


def clean_markdown_body(body: str, *, media: str = "", title: str = "") -> str:
    """Clean scraped Markdown body into pure, RAG-ready editorial text."""
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\xa0", " ")
    text = re.sub(r"[\u200b\ufeff\u200e\u200f]", "", text)
    text = re.sub(r"\\\n", " ", text)

    # Remove privacy/cookie walls (specific patterns + generic fallback)
    for pat in _PRIVACY_BLOCK_PATTERNS:
        text = pat.sub("", text)
    text = _strip_generic_cookie_edges(text)

    # Strip all images & reference definitions before flattening links
    text = _IMAGE_RE.sub("", text)
    text = _REF_IMAGE_RE.sub("", text)
    text = _EMPTY_OR_ACTION_LINK_RE.sub("", text)
    text = _AUTOLINK_RE.sub("", text)

    for pat in _MEDIA_HEADER_PATTERNS.get(media, ()):
        text = pat.sub("", text)

    # Remove inline "Más Noticias" blocks and standalone card links
    # Flatten Setext-underlined standalone links before dropping card links
    text = re.sub(
        rf'^[ \t]*\[([^\[\]\n]+)\]\(({_HTTP_URL_PATTERN})(?:\s+"[^"]*")?\)[ \t]*\n([=-]{{3,}})',
        r"\1\n\3",
        text,
        flags=re.M,
    )
    text = _strip_inline_related_blocks(text)
    text = _STANDALONE_LINK_LINE_RE.sub("", text)

    # Cut trailing comment/footer/related sections
    m_tail = _TRAILING_CUTOFF_RE.search(text)
    if m_tail:
        text = text[: m_tail.start()]

    # Remove nav/breadcrumb/tag/related-news bullet lists while links are still visible
    lines = _strip_link_only_bullet_blocks(text.splitlines())
    text = "\n".join(lines)

    # Convert inline and reference links to anchor text, remove ref defs and stray HTML attrs
    text = _REF_LINK_DEF_RE.sub("", text)
    text = _REF_LINK_RE.sub(r"\1", text)
    text = _INLINE_LINK_RE.sub(r"\1", text)
    text = re.sub(r'\S+\s+target="\\?_self"[^>\n]*>', "", text)
    text = re.sub(r"\n+([,;.:!?])", r"\1", text)
    text = html.unescape(text)

    # Clean line-by-line UI noise, duplicate Setext title, and orphan dividers
    norm_title = _normalize_for_compare(title) if title else ""
    cleaned_lines: list[str] = []
    seen_h1 = False
    raw_lines = text.splitlines()
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i].rstrip()
        stripped = line.strip()

        if stripped.startswith("# ") and not seen_h1:
            seen_h1 = True
            cleaned_lines.append(stripped)
            i += 1
            continue

        if i + 1 < len(raw_lines) and re.match(r"^[=-]{3,}$", raw_lines[i + 1].strip()):
            heading_text = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", stripped).strip()
            if not heading_text or (norm_title and _normalize_for_compare(heading_text) == norm_title):
                i += 2
                continue
            level = "#" if raw_lines[i + 1].strip().startswith("=") else "##"
            cleaned_lines.append(f"{level} {heading_text}")
            i += 2
            continue

        if norm_title and _normalize_for_compare(stripped) == norm_title and not stripped.startswith("#"):
            i += 1
            continue

        plain = re.sub(r"^#{1,6}\s*", "", stripped)
        plain = re.sub(r"[*_`]+", "", plain).strip()
        lowered = plain.lower()
        if (
            lowered in _NOISE_LINES_EXACT
            or any(lowered.startswith(pref) for pref in _NOISE_LINE_PREFIXES)
            or re.fullmatch(r"\d+\s+seconds?\s+of\s+.*", lowered)
            or re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", stripped)
            or re.fullmatch(r"\d{1,2}:\d{2}\s*\\?-\s*\d{1,2}:\d{2}", stripped)
            or re.fullmatch(r"\d{1,4}\s+ir a los comentarios", lowered)
            or _is_bare_ui_counter(raw_lines, i)
            or re.fullmatch(r"https?://\S+", stripped)
            or re.fullmatch(r"[-*_]{3,}|\*\s+\*\s+\*", stripped)
            or re.fullmatch(r"[*+•-]\s*", stripped)
            or re.fullmatch(r"#{1,6}\s*", stripped)
            or stripped in ("×", "‹›", "+ −", ")", ">")
        ):
            i += 1
            continue

        line = re.sub(r"^(#{1,6})\s+(?:[-*+]\s+)+", r"\1 ", line)
        line = re.sub(r"^\*\s+\*\s+", "* ", line)
        cleaned_lines.append(re.sub(r" {2,}", " ", line))
        i += 1

    result = "\n".join(cleaned_lines)
    result = re.sub(r"\n{3,}", "\n\n", result).strip()

    if title and not result.startswith(f"# {title}"):
        result = f"# {title}\n\n{result}" if result else f"# {title}"

    return result + "\n"


def is_non_editorial(
    meta: dict[str, Any], word_count: int, min_words: int, *, body: str = ""
) -> str | None:
    """Return a skip reason if the document is a 404, legal/promo/webcam page, or too short."""
    title = str(meta.get("title") or "").strip()
    url = str(meta.get("url") or "").strip()
    image_url = str(meta.get("image_url") or "").strip()
    if _NON_EDITORIAL_TITLE_RE.search(title) or _NON_EDITORIAL_URL_RE.search(url):
        return "non_editorial_legal_or_404"
    if "/CAMARAS_WEB/" in image_url or (
        meta.get("media") == "g24"
        and body
        and re.search(r"Cámara\s+(?:web\s+)?(?:móbil\s+|fixa\s+)?situada\b", body[:500], re.I)
    ):
        return "non_editorial_webcam"
    if re.match(
        r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .-]{2,35}\s+\d+\s*-\s*\d+\s+[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .-]{2,35}$",
        title,
    ) and word_count < 60:
        return "non_editorial_sports_score"
    sec_lower = str(meta.get("section") or "").strip().lower()
    topic_lower = str(meta.get("topic") or "").strip().lower()
    if sec_lower in ("", "noticias", "actualidad") and topic_lower == "actualidad":
        tags_lower = {str(t).strip().lower() for t in (meta.get("tags") or []) if t}
        if tags_lower & _NON_EDITORIAL_TAGS:
            return "non_editorial_entertainment"
    if min_words > 0 and word_count < min_words:
        return f"below_min_words({word_count}<{min_words})"
    return None


def discover_markdown_files(
    input_dir: Path,
    selected_media: set[str] | None = None,
) -> list[Path]:
    """Find all raw Markdown files under ``input_dir`` (nested media dirs or root files)."""
    files: list[Path] = []
    if not input_dir.exists():
        return files

    if not selected_media:
        files.extend(sorted(p for p in input_dir.glob("*.md") if p.is_file()))

    for child in sorted(input_dir.iterdir()):
        if not child.is_dir() or child.name in _IGNORED_SUBDIRS:
            continue
        if selected_media and child.name not in selected_media:
            continue
        files.extend(sorted(child.rglob("*.md")))
    return files


_MADRID_TZ = ZoneInfo("Europe/Madrid")
_LIVE_SIGNAL_RE = re.compile(
    r"\b(?:en directo|directo|última hora|ultima hora|minuto a minuto)\b",
    re.I,
)
_LIVE_TITLE_PREFIX_RE = re.compile(
    r"^(?:última hora[^:]{0,100},?\s*en directo|en directo|última hora)\s*[:|]\s*",
    re.I,
)
_LIVE_HEADING_IGNORE: frozenset[str] = frozenset(
    {
        "elecciones 29n",
        "últimas noticias españa",
        "reparto de escaños en el congreso",
        "minuto a minuto",
        "la lucha por el último escaño",
        "listado de los diputados electos por euskadi y navarra",
    }
)
_TIMESTAMP_LINE_RE = re.compile(
    r"^(?:"
    r"(?P<h>\d{1,2})[.:](?P<m>\d{2})(?:\s*(?P<d>\d{2}/\d{2}/\d{4}))?(?:\s*(?:h|comparte))?|"
    r"(?:lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo)\s+"
    r"(?P<dom>\d{1,2}),\s*(?P<eh>\d{1,2})[.:](?P<em>\d{2})h?"
    r")$",
    re.I,
)
_ELPAIS_PUB_RE = re.compile(
    r"^Publicado a las:\s*(?P<h>\d{1,2}):(?P<m>\d{2})\s+(?:CET|CEST)\s+(?P<d>\d{2}/\d{2}/\d{4})"
    r"(?:\s+y\s+modificado.*)?$",
    re.I,
)


def _base_madrid_date(meta: dict[str, Any]) -> date:
    """Resolve the fallback local Europe/Madrid date from article metadata."""
    for key in ("modified_at", "published_at", "scraped_at"):
        raw = meta.get(key)
        if not raw:
            continue
        if isinstance(raw, datetime):
            dt = raw if raw.tzinfo else raw.replace(tzinfo=_MADRID_TZ)
            return dt.astimezone(_MADRID_TZ).date()
        if isinstance(raw, date):
            return raw
        text = str(raw).strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_MADRID_TZ)
            return dt.astimezone(_MADRID_TZ).date()
        except ValueError:
            continue
    return datetime.now(_MADRID_TZ).date()


def _parse_live_timestamp(line: str, base_date: date) -> str | None:
    """Parse a live-blog timestamp line into an ISO-8601 string in Europe/Madrid."""
    m = _TIMESTAMP_LINE_RE.match(line.strip())
    if not m:
        return None
    if m.group("h") is not None:
        hour, minute = int(m.group("h")), int(m.group("m"))
        date_str = m.group("d")
        if date_str:
            day, month, year = (int(x) for x in date_str.split("/"))
            entry_date = date(year, month, day)
        else:
            entry_date = base_date
    else:
        hour, minute = int(m.group("eh")), int(m.group("em"))
        day_of_month = int(m.group("dom"))
        try:
            entry_date = base_date.replace(day=day_of_month)
        except ValueError:
            entry_date = base_date

    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return datetime(
        entry_date.year, entry_date.month, entry_date.day, hour, minute, tzinfo=_MADRID_TZ
    ).isoformat()


def _clean_entry_title(raw_title: str) -> str:
    """Normalize a live-blog entry heading into a clean standalone headline."""
    t = re.sub(r"^#{1,6}\s*", "", raw_title).strip()
    t = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", t).strip()
    if (t.startswith("**") and t.endswith("**")) or (t.startswith("_") and t.endswith("_")):
        t = t.strip("*_").strip()
    t = _LIVE_TITLE_PREFIX_RE.sub("", t).strip()
    t = re.sub(r"\s+", " ", t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _first_paragraph_summary(body_lines: list[str], max_chars: int = 240) -> str | None:
    """Build a short description from the first prose paragraph of an entry."""
    for line in body_lines:
        s = line.strip()
        if not s or s.startswith("#") or _TIMESTAMP_LINE_RE.match(s):
            continue
        plain = re.sub(r"[*_`]+", "", s).strip()
        if len(plain) > max_chars:
            return plain[: max_chars - 1].rstrip() + "…"
        return plain
    return None


def _is_live_blog_candidate(meta: dict[str, Any], cleaned_body: str) -> bool:
    """Return True if metadata or headings indicate a multi-entry live-blog feed."""
    title = str(meta.get("title") or "")
    url = str(meta.get("url") or "")
    tags = meta.get("tags") or []
    if (
        _LIVE_SIGNAL_RE.search(title)
        or _LIVE_SIGNAL_RE.search(url)
        or any(_LIVE_SIGNAL_RE.search(str(t)) for t in tags)
    ):
        return True
    return bool(re.search(r"^#{2,4}\s+minuto a minuto\s*$", cleaned_body, re.I | re.M))


def _split_heading_entries(
    lines: list[str],
    base_date: date,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Split live blogs whose entries are delimited by ``##`` / ``###`` / ``####`` headings."""
    heading_indices: list[int] = []
    for idx, line in enumerate(lines):
        m = re.match(r"^(#{2,4})\s+(.+)$", line.strip())
        if not m:
            continue
        plain_h = _clean_entry_title(m.group(2)).lower()
        if plain_h in _LIVE_HEADING_IGNORE:
            continue
        heading_indices.append(idx)

    if len(heading_indices) < 3:
        return lines, []

    # Cut intro before any leading timestamp attached to the first entry
    first_idx = heading_indices[0]
    intro_end = first_idx
    if intro_end > 0 and _TIMESTAMP_LINE_RE.match(lines[intro_end - 1].strip()):
        intro_end -= 1
    elif intro_end > 1 and not lines[intro_end - 1].strip() and _TIMESTAMP_LINE_RE.match(lines[intro_end - 2].strip()):
        intro_end -= 2
    intro_lines = lines[:intro_end]

    entries: list[dict[str, Any]] = []
    for pos, h_idx in enumerate(heading_indices):
        end_idx = heading_indices[pos + 1] if pos + 1 < len(heading_indices) else len(lines)

        entry_ts: str | None = None
        for back in (1, 2):
            if h_idx - back >= 0:
                parsed_ts = _parse_live_timestamp(lines[h_idx - back], base_date)
                if parsed_ts:
                    entry_ts = parsed_ts
                    break

        # Exclude trailing timestamp belonging to the next entry
        if pos + 1 < len(heading_indices):
            for back in (1, 2):
                if end_idx - back > h_idx and _TIMESTAMP_LINE_RE.match(lines[end_idx - back].strip()):
                    end_idx -= back
                    break

        raw_heading = re.match(r"^#{2,4}\s+(.+)$", lines[h_idx].strip()).group(1)  # type: ignore[union-attr]
        entry_title = _clean_entry_title(raw_heading)
        body_lines: list[str] = []
        for bl in lines[h_idx + 1 : end_idx]:
            s = bl.strip()
            if not entry_ts:
                parsed_ts = _parse_live_timestamp(s, base_date)
                if parsed_ts:
                    entry_ts = parsed_ts
                    continue
            if _TIMESTAMP_LINE_RE.match(s):
                continue
            body_lines.append(bl)

        entries.append(
            {
                "title": entry_title,
                "published_at": entry_ts,
                "body_lines": body_lines,
            }
        )
    return intro_lines, entries


def _split_elpais_entries(
    lines: list[str],
    base_date: date,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Split El País live blogs where entries end with ``Publicado a las: ...``."""
    pub_indices = [idx for idx, line in enumerate(lines) if _ELPAIS_PUB_RE.match(line.strip())]
    if len(pub_indices) < 3:
        return lines, []

    blocks: list[tuple[int, int, str]] = []
    start = 0
    for p_idx in pub_indices:
        m = _ELPAIS_PUB_RE.match(lines[p_idx].strip())
        ts = None
        if m:
            day, month, year = (int(x) for x in m.group("d").split("/"))
            ts = datetime(
                year, month, day, int(m.group("h")), int(m.group("m")), tzinfo=_MADRID_TZ
            ).isoformat()
        blocks.append((start, p_idx, ts or ""))
        start = p_idx + 1

    intro_lines: list[str] = []
    entries: list[dict[str, Any]] = []
    for b_idx, (b_start, b_end, ts) in enumerate(blocks):
        chunk_paras = [p.strip() for p in "\n".join(lines[b_start:b_end]).split("\n\n") if p.strip()]
        if b_idx == 0 and len(chunk_paras) > 3:
            # Keep editorial lead/overview paragraphs before the first entry author/headline
            intro_lines = "\n\n".join(chunk_paras[:-3]).splitlines()
            chunk_paras = chunk_paras[-3:]

        entry_author: str | None = None
        if len(chunk_paras) >= 3 and len(chunk_paras[0]) <= 65 and "\n" not in chunk_paras[0]:
            entry_author = chunk_paras.pop(0)

        if len(chunk_paras) < 2:
            continue
        entry_title = _clean_entry_title(chunk_paras[0])
        body_lines = "\n\n".join(chunk_paras[1:]).splitlines()
        entries.append(
            {
                "title": entry_title,
                "published_at": ts or None,
                "author": [entry_author] if entry_author else None,
                "body_lines": body_lines,
            }
        )

    return intro_lines, entries


def _split_bold_minuto_entries(
    lines: list[str],
    base_date: date,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Split ``Minuto a minuto`` sections formatted as ``**Headline**: body`` paragraphs."""
    marker_idx = next(
        (i for i, l in enumerate(lines) if re.match(r"^#{2,4}\s+minuto a minuto\s*$", l.strip(), re.I)),
        None,
    )
    if marker_idx is None:
        return lines, []

    intro_lines = lines[:marker_idx]
    entries: list[dict[str, Any]] = []
    for line in lines[marker_idx + 1 :]:
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^\*\*([^*]{4,180})\*\*\s*:\s*(.+)$", s)
        if not m:
            m = re.match(r"^\*\*([^*]{4,180}):\*\*\s*(.+)$", s)
        if m:
            entries.append(
                {
                    "title": _clean_entry_title(m.group(1)),
                    "published_at": None,
                    "body_lines": [m.group(2).strip()],
                }
            )
    if len(entries) < 3:
        return lines, []
    return intro_lines, entries


def split_live_blog_entries(
    cleaned_body: str,
    meta: dict[str, Any],
    *,
    min_words: int = 25,
) -> tuple[str, list[dict[str, Any]]]:
    """Split a cleaned live-blog document into ``(intro_body, entry_dicts)``.

    Returns ``(cleaned_body, [])`` when the document is a regular single article or
    fewer than 3 valid editorial entries are found.
    """
    if not _is_live_blog_candidate(meta, cleaned_body):
        return cleaned_body, []

    lines = cleaned_body.splitlines()
    base_date = _base_madrid_date(meta)

    intro_lines, raw_entries = _split_elpais_entries(lines, base_date)
    if len(raw_entries) < 3:
        intro_lines, raw_entries = _split_heading_entries(lines, base_date)
    if len(raw_entries) < 3:
        intro_lines, raw_entries = _split_bold_minuto_entries(lines, base_date)
    if len(raw_entries) < 3:
        return cleaned_body, []

    valid_entries: list[dict[str, Any]] = []
    for entry in raw_entries:
        title = entry["title"]
        if not title:
            continue
        prose = "\n".join(entry["body_lines"]).strip()
        prose = re.sub(r"\n{3,}", "\n\n", prose)
        if not prose:
            continue
        body_text = f"# {title}\n\n{prose}\n"
        wc = len(re.findall(r"\b\w+\b", body_text))
        if min_words > 0 and wc < min_words:
            continue
        valid_entries.append(
            {
                "title": title,
                "published_at": entry.get("published_at"),
                "author": entry.get("author"),
                "description": _first_paragraph_summary(entry["body_lines"]),
                "body": body_text,
                "word_count": wc,
            }
        )

    if len(valid_entries) < 3:
        return cleaned_body, []

    timestamped_count = sum(1 for e in valid_entries if e.get("published_at"))
    if timestamped_count < 3 and len(valid_entries) < 6:
        return cleaned_body, []

    intro_body = "\n".join(intro_lines).strip()
    intro_body = re.sub(r"\n{3,}", "\n\n", intro_body)
    if intro_body:
        intro_body += "\n"
    return intro_body, valid_entries


def _render_markdown_with_frontmatter(meta: dict[str, Any], body: str) -> str:
    """Serialize YAML frontmatter and Markdown body."""
    if not meta:
        return body
    yaml_block = yaml.safe_dump(
        meta,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    ).strip()
    return f"---\n{yaml_block}\n---\n\n{body}"


def is_cleaned_output_present(output_dir: Path, rel: Path) -> bool:
    """Return True if a cleaned file or split live-blog outputs exist for ``rel``."""
    dst = output_dir / rel
    if dst.exists():
        return True
    if not dst.parent.exists():
        return False
    return any(dst.parent.glob(f"{dst.stem}__*.md"))


def _write_single_cleaned_entry(
    *,
    meta: dict[str, Any],
    cleaned_body: str,
    word_count: int,
    output_path: Path,
    seen_ids: set[str] | None,
    seen_titles: set[str] | None,
    seen_hashes: set[str] | None,
    dry_run: bool,
) -> dict[str, Any]:
    media = str(meta.get("media") or "")
    title = str(meta.get("title") or "")
    article_id = str(meta.get("article_id") or "").strip()
    title_key = f"{media}::{_normalize_for_compare(title)}" if title else ""
    body_hash = hashlib.sha256(" ".join(cleaned_body.split()).encode("utf-8")).hexdigest()[:16]

    if (
        (seen_ids is not None and article_id and article_id in seen_ids)
        or (seen_titles is not None and title_key and title_key in seen_titles)
        or (seen_hashes is not None and body_hash in seen_hashes)
    ):
        if not dry_run and output_path.exists():
            output_path.unlink()
        return {"skipped_reason": "duplicate_article", "output_bytes": 0, "written": False}

    if seen_ids is not None and article_id:
        seen_ids.add(article_id)
    if seen_titles is not None and title_key:
        seen_titles.add(title_key)
    if seen_hashes is not None:
        seen_hashes.add(body_hash)

    if meta:
        updated_meta = dict(meta)
        updated_meta["word_count"] = word_count
        updated_meta["cleaned_at"] = datetime.now(timezone.utc).isoformat()
        final_text = _render_markdown_with_frontmatter(updated_meta, cleaned_body)
    else:
        final_text = cleaned_body

    if not dry_run:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(final_text, encoding="utf-8")

    return {
        "skipped_reason": None,
        "output_bytes": len(final_text.encode("utf-8")),
        "written": True,
    }


def clean_article_file(
    input_path: Path,
    output_path: Path,
    *,
    min_words: int = 25,
    seen_ids: set[str] | None = None,
    seen_titles: set[str] | None = None,
    seen_hashes: set[str] | None = None,
    dry_run: bool = False,
    split_live_blogs: bool = True,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Clean one Markdown file and write RAG-ready output (splitting multi-entry live blogs)."""
    raw_text = input_path.read_text(encoding="utf-8")
    meta, raw_body = _split_frontmatter(raw_text)

    media = str(meta.get("media") or "")
    title = str(meta.get("title") or "")
    article_id = str(meta.get("article_id") or "").strip()
    parent_url = str(meta.get("url") or "").strip()
    cleaned_body = clean_markdown_body(raw_body, media=media, title=title)
    word_count = len(re.findall(r"\b\w+\b", cleaned_body))
    input_bytes = len(raw_text.encode("utf-8"))

    skip_reason = is_non_editorial(meta, word_count, min_words, body=cleaned_body)
    if skip_reason:
        if not dry_run and output_path.exists():
            output_path.unlink()
        return {
            "media": media or "unknown",
            "skipped_reason": skip_reason,
            "input_bytes": input_bytes,
            "output_bytes": 0,
            "word_count": word_count,
            "output_path": str(output_path),
            "output_paths": [],
            "split_entries": 0,
        }

    if overwrite and not dry_run and output_path.parent.exists():
        for stale in output_path.parent.glob(f"{output_path.stem}__*.md"):
            stale.unlink()

    intro_body, live_entries = (
        split_live_blog_entries(cleaned_body, meta, min_words=min_words)
        if split_live_blogs and meta
        else (cleaned_body, [])
    )

    if not live_entries:
        write_res = _write_single_cleaned_entry(
            meta=meta,
            cleaned_body=cleaned_body,
            word_count=word_count,
            output_path=output_path,
            seen_ids=seen_ids,
            seen_titles=seen_titles,
            seen_hashes=seen_hashes,
            dry_run=dry_run,
        )
        return {
            "media": media or "unknown",
            "skipped_reason": write_res["skipped_reason"],
            "input_bytes": input_bytes,
            "output_bytes": write_res["output_bytes"],
            "word_count": word_count,
            "output_path": str(output_path),
            "output_paths": [str(output_path)] if write_res["written"] else [],
            "split_entries": 0,
        }

    output_paths: list[str] = []
    total_output_bytes = 0
    total_words = 0

    intro_prose = re.sub(r"^#\s+.*$", "", intro_body, count=1, flags=re.M).strip()
    intro_prose_wc = len(re.findall(r"\b\w+\b", intro_prose))
    intro_wc = len(re.findall(r"\b\w+\b", intro_body))
    if intro_prose_wc >= min_words:
        intro_res = _write_single_cleaned_entry(
            meta=meta,
            cleaned_body=intro_body,
            word_count=intro_wc,
            output_path=output_path,
            seen_ids=seen_ids,
            seen_titles=seen_titles,
            seen_hashes=seen_hashes,
            dry_run=dry_run,
        )
        if intro_res["written"]:
            output_paths.append(str(output_path))
            total_output_bytes += intro_res["output_bytes"]
            total_words += intro_wc
    elif not dry_run and output_path.exists():
        output_path.unlink()

    split_count = 0
    for entry in live_entries:
        entry_title = entry["title"]
        entry_key = f"{parent_url or article_id}::{_normalize_for_compare(entry_title)}"
        entry_id = hashlib.sha256(entry_key.encode("utf-8")).hexdigest()[:16]
        entry_url = f"{parent_url}#entry-{entry_id}" if parent_url else ""
        entry_path = output_path.with_name(f"{output_path.stem}__{entry_id}.md")

        entry_meta = dict(meta)
        entry_meta["article_id"] = entry_id
        entry_meta["title"] = entry_title
        if entry.get("description"):
            entry_meta["description"] = entry["description"]
        if entry_url:
            entry_meta["url"] = entry_url
        if entry.get("author"):
            entry_meta["author"] = entry["author"]
        if entry.get("published_at"):
            entry_meta["published_at"] = entry["published_at"]
        entry_meta["parent_article_id"] = article_id
        if parent_url:
            entry_meta["parent_url"] = parent_url

        entry_res = _write_single_cleaned_entry(
            meta=entry_meta,
            cleaned_body=entry["body"],
            word_count=entry["word_count"],
            output_path=entry_path,
            seen_ids=seen_ids,
            seen_titles=seen_titles,
            seen_hashes=seen_hashes,
            dry_run=dry_run,
        )
        if entry_res["written"]:
            split_count += 1
            output_paths.append(str(entry_path))
            total_output_bytes += entry_res["output_bytes"]
            total_words += entry["word_count"]

    if not output_paths:
        return {
            "media": media or "unknown",
            "skipped_reason": "duplicate_article",
            "input_bytes": input_bytes,
            "output_bytes": 0,
            "word_count": word_count,
            "output_path": str(output_path),
            "output_paths": [],
            "split_entries": 0,
        }

    return {
        "media": media or "unknown",
        "skipped_reason": None,
        "input_bytes": input_bytes,
        "output_bytes": total_output_bytes,
        "word_count": total_words,
        "output_path": output_paths[0],
        "output_paths": output_paths,
        "split_entries": split_count,
    }


def _load_existing_cleaned_keys(output_dir: Path) -> tuple[set[str], set[str], set[str]]:
    """Index already-cleaned files in ``output_dir`` for incremental deduplication."""
    ids: set[str] = set()
    titles: set[str] = set()
    hashes: set[str] = set()
    if not output_dir.exists():
        return ids, titles, hashes
    for p in output_dir.rglob("*.md"):
        try:
            meta, body = _split_frontmatter(p.read_text(encoding="utf-8"))
        except OSError:
            continue
        aid = str(meta.get("article_id") or "").strip()
        if aid:
            ids.add(aid)
        media = str(meta.get("media") or "")
        title = str(meta.get("title") or "")
        if title:
            titles.add(f"{media}::{_normalize_for_compare(title)}")
        hashes.add(hashlib.sha256(" ".join(body.split()).encode("utf-8")).hexdigest()[:16])
    return ids, titles, hashes


def run_cleaning(
    *,
    input_dir: Path = DEFAULT_INPUT_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    selected_media: set[str] | None = None,
    min_words: int = 25,
    overwrite: bool = False,
    dry_run: bool = False,
    split_live_blogs: bool = True,
) -> dict[str, Any]:
    """Identify, deduplicate, and clean all ``.md`` files for RAG indexing."""
    candidates = discover_markdown_files(input_dir, selected_media=selected_media)

    if overwrite:
        seen_ids, seen_titles, seen_hashes = set(), set(), set()
    else:
        seen_ids, seen_titles, seen_hashes = _load_existing_cleaned_keys(output_dir)

    processed = 0
    written_files = 0
    split_live_blogs_count = 0
    split_entries_created = 0
    skipped_existing = 0
    skipped_non_editorial = 0
    skipped_duplicate = 0
    errors: list[dict[str, str]] = []
    by_media: dict[str, int] = defaultdict(int)
    bytes_before = 0
    bytes_after = 0
    sample_outputs: list[str] = []

    for src in candidates:
        rel = src.relative_to(input_dir)
        dst = output_dir / rel
        if not overwrite and is_cleaned_output_present(output_dir, rel):
            skipped_existing += 1
            continue
        try:
            res = clean_article_file(
                src,
                dst,
                min_words=min_words,
                seen_ids=seen_ids,
                seen_titles=seen_titles,
                seen_hashes=seen_hashes,
                dry_run=dry_run,
                split_live_blogs=split_live_blogs,
                overwrite=overwrite,
            )
            if res["skipped_reason"] == "duplicate_article":
                skipped_duplicate += 1
                continue
            if res["skipped_reason"]:
                skipped_non_editorial += 1
                continue
            processed += 1
            written_count = len(res.get("output_paths") or [res["output_path"]])
            written_files += written_count
            if res.get("split_entries", 0) > 0:
                split_live_blogs_count += 1
                split_entries_created += int(res["split_entries"])
            by_media[res["media"]] += written_count
            bytes_before += res["input_bytes"]
            bytes_after += res["output_bytes"]
            if len(sample_outputs) < 10:
                sample_outputs.append(res["output_path"])
        except Exception as exc:
            errors.append({"file": str(src), "error": str(exc)})

    reduction_pct = (
        round((1 - (bytes_after / bytes_before)) * 100, 2) if bytes_before > 0 else 0.0
    )

    return {
        "dry_run": dry_run,
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "total_discovered": len(candidates),
        "processed": processed,
        "written_files": written_files,
        "split_live_blogs": split_live_blogs_count,
        "split_entries_created": split_entries_created,
        "skipped_existing": skipped_existing,
        "skipped_non_editorial": skipped_non_editorial,
        "skipped_duplicate": skipped_duplicate,
        "errors_count": len(errors),
        "bytes_before": bytes_before,
        "bytes_after": bytes_after,
        "size_reduction_percent": reduction_pct,
        "processed_by_media": dict(sorted(by_media.items())),
        "sample_outputs": sample_outputs,
        "errors": errors,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clean scraped news Markdown files for RAG indexing."
    )
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--media", nargs="+", help="Optional media folder names to clean.")
    parser.add_argument(
        "--min-words",
        type=int,
        default=25,
        help="Minimum word count required for RAG indexing (default: 25, 0 to disable).",
    )
    parser.add_argument("--overwrite", action="store_true", help="Re-clean existing output files.")
    parser.add_argument("--dry-run", action="store_true", help="Report stats without writing files.")
    parser.add_argument(
        "--no-split-live-blogs",
        action="store_true",
        help="Keep multi-entry live blogs as a single Markdown file.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary = run_cleaning(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        selected_media=set(args.media) if args.media else None,
        min_words=args.min_words,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        split_live_blogs=not args.no_split_live_blogs,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["errors_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

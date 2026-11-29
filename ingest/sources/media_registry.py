"""Per-media URL filtering, topic classification, and Markdown+metadata normalization.

Every pattern here was derived from inspecting live Firecrawl ``/v2/crawl``
and ``/v2/scrape`` outputs across all 44 global URLs in ``data/url.txt``.
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlparse, urlunparse

import yaml


_SPANISH_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

# Sections excluded by default (non-political/non-socioeconomic fluff or commercial)
DEFAULT_EXCLUDED_SECTIONS: frozenset[str] = frozenset(
    {
        "ahorro-inteligente",
        "animaleros",
        "area-usuario",
        "bc",
        "branded",
        "branded-content",
        "carretera-y-manta",
        "cinemania",
        "comunidad",
        "cp",
        "cultura",
        "culturas",
        "cupones",
        "curioso",
        "deportes",
        "eguraldia",
        "el-tiempo",
        "en-ruta",
        "estilo-de-vida",
        "gastronomia",
        "gente",
        "gonzoo",
        "horoscopo",
        "juegos",
        "la-buena-vida",
        "loterias",
        "mascotas",
        "mira",
        "motor",
        "ofertas-descuentos",
        "pasatiempos",
        "psicologia-y-mente",
        "public",  # Catalan mirror edition on publico.es
        "recetas",
        "restaurantes",
        "television",
        "theluxonomist",
        "uwu",
        "viajes",
        "videojuegos",
        "virales",
        "yo-animal",
    }
)

# Canonical topic taxonomy for cross-outlet RAG comparison
_TOPIC_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "economia",
        (
            "economia",
            "economía",
            "lainformacion",
            "empresa-e-laboral",
            "enerxia-e-consumo",
            "finanzas",
            "trabajo",
            "laboral",
        ),
    ),
    (
        "ciencia_tecnologia",
        (
            "ciencia-y-tecnologia",
            "ciencia-e-tecnolox",
            "tecnologia",
            "tecnología",
            "ciencia",
            "ciencias",
            "ikusmiran",
        ),
    ),
    (
        "sociedad",
        (
            "sociedad",
            "sociedade",
            "mujer",
            "igualdade",
            "igualdad",
            "m-ambiente",
            "medio-ambiente",
            "medioambiente",
            "sucesos",
            "educacion",
            "educación",
            "salud",
            "sanidad",
            "capaces",
        ),
    ),
    ("internacional", ("internacional", "mundo")),
    (
        "politica_nacional",
        (
            "politica",
            "política",
            "nacional",
            "espana",
            "españa",
            "memoria-publica",
            "partidos",
            "gobierno",
            "tribunales",
            "congreso",
            "elecciones",
            "madrid",
            "cataluna",
            "catalunya",
            "andalucia",
            "galicia",
            "euskadi",
            "pais-vasco",
            "valencia",
            "comunidad-valenciana",
            "aragon",
            "asturias",
            "baleares",
            "canarias",
            "cantabria",
            "castilla-la-mancha",
            "castilla-y-leon",
            "ceuta",
            "extremadura",
            "larioja",
            "melilla",
            "murcia",
            "navarra",
        ),
    ),
    ("opinion", ("opinion", "opinión", "blogs_opinion", "tremending")),
)


@dataclass(frozen=True)
class MediaConfig:
    """Configuration defining how to detect and normalize articles for one outlet."""

    key: str
    domain: str
    article_regex: re.Pattern[str]
    excluded_sections: frozenset[str] = DEFAULT_EXCLUDED_SECTIONS
    title_suffix_regex: re.Pattern[str] | None = None
    default_language: str = "es"


MEDIA_CONFIGS: dict[str, MediaConfig] = {
    "www.20minutos.es": MediaConfig(
        key="20minutos",
        domain="www.20minutos.es",
        article_regex=re.compile(
            r"^https?://www\.20minutos\.es/"
            r"(?!estaticos/|tags/|autores/|edicion_impresa/|videoplayer/|especiales/|area-usuario/)"
            r".+_\d+_\d+\.html$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*20minutos(?:\.es)?\s*$", re.I),
    ),
    "www.antena3.com": MediaConfig(
        key="antena3",
        domain="www.antena3.com",
        article_regex=re.compile(
            r"^https?://www\.antena3\.com/noticias/"
            r"(?!embed/|temas/|autores/|especiales/|loterias/)"
            r".+_[0-9]{8}[0-9a-f]+\.html$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*Antena 3 Noticias\s*$", re.I),
    ),
    "www.publico.es": MediaConfig(
        key="diario_publico",
        domain="www.publico.es",
        article_regex=re.compile(
            r"^https?://www\.publico\.es/"
            r"(?!info/|estaticos/|especial/|videos/|autores/|comunidad/|cp/)"
            r".+\.html$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*Público\s*$", re.I),
    ),
    "orain.eus": MediaConfig(
        key="eitb",
        domain="orain.eus",
        article_regex=re.compile(r"^https?://orain\.eus/es/.+/\d{4}/\d{2}/\d{2}/[^/]+/?$"),
        title_suffix_regex=re.compile(r"\s*\|\s*ORAIN\s*$", re.I),
    ),
    "www.g24.gal": MediaConfig(
        key="g24",
        domain="www.g24.gal",
        article_regex=re.compile(r"^https?://www\.g24\.gal/-/[^?#]+$"),
        title_suffix_regex=re.compile(r"\s*-\s*G24\s*$", re.I),
        default_language="gl",
    ),
    "www.telecinco.es": MediaConfig(
        key="telecinco",
        domain="www.telecinco.es",
        article_regex=re.compile(r"^https?://www\.telecinco\.es/noticias/.+_\d+_\d+\.html$"),
        title_suffix_regex=re.compile(r"\s*\|\s*(?:Informativos )?Telecinco\s*$", re.I),
    ),
    "www.rtve.es": MediaConfig(
        key="rtve",
        domain="www.rtve.es",
        article_regex=re.compile(r"^https?://www\.rtve\.es/noticias/\d{8}/[^/]+/\d+\.shtml$"),
        title_suffix_regex=re.compile(r"\s*-\s*RTVE\.es\s*$", re.I),
    ),
    "www.mediasetinfinity.es": MediaConfig(
        key="lacuatro",
        domain="www.mediasetinfinity.es",
        article_regex=re.compile(
            r"^https?://www\.mediasetinfinity\.es/noticias/noticias-cuatro/[^?#]+_MS[0-9A-Za-z_]+$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*Mediaset Infinity\s*$", re.I),
    ),
}


def get_media_config(url: str) -> MediaConfig | None:
    """Return the :class:`MediaConfig` matching the URL's host, or None."""
    netloc = urlparse(url).netloc.lower()
    return MEDIA_CONFIGS.get(netloc)


def canonicalize_url(url: str) -> str:
    """Strip fragments and tracking query parameters from a URL."""
    parsed = urlparse(url.strip())
    return urlunparse((parsed.scheme, parsed.netloc.lower(), parsed.path, "", "", ""))


def is_article_url(url: str, *, include_all_sections: bool = False) -> tuple[bool, str | None]:
    """Return ``(True, media_key)`` if ``url`` is an editorial news article URL."""
    clean = canonicalize_url(url)
    cfg = get_media_config(clean)
    if cfg is None:
        return False, None

    if not cfg.article_regex.match(clean):
        return False, None

    if not include_all_sections and cfg.excluded_sections:
        parts = [p.lower() for p in urlparse(clean).path.split("/") if p]
        for seg in parts[:3]:
            if seg in cfg.excluded_sections:
                return False, None

    return True, cfg.key


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _first_str(value: Any) -> str | None:
    """Coerce string or list-of-strings metadata fields into a clean single string."""
    if value is None:
        return None
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return _clean_text(item)
        return None
    if isinstance(value, str) and value.strip():
        return _clean_text(value)
    return None


def _extract_authors(meta: dict[str, Any], media_key: str, markdown: str) -> list[str]:
    """Normalize author names across heterogeneous outlet metadata conventions."""
    raw_candidates: list[str] = []
    for key in ("author", "autor", "Author", "article:author"):
        val = meta.get(key)
        if isinstance(val, list):
            raw_candidates.extend(str(v) for v in val if v)
        elif isinstance(val, str) and val.strip():
            raw_candidates.append(val)

    authors: list[str] = []
    for cand in raw_candidates:
        for part in re.split(r"[,;/|]+", cand):
            cleaned = _clean_text(part)
            if cleaned and cleaned not in authors:
                authors.append(cleaned)

    if not authors and media_key == "telecinco":
        m = re.search(r"\[([^\]]+)\]\(https://www\.telecinco\.es/autores/[^)]+\)", markdown)
        if m:
            authors.append(_clean_text(m.group(1)))
    if not authors and media_key == "lacuatro":
        authors.append("Noticias Cuatro")
    if not authors and media_key == "g24":
        authors.append("G24.gal")

    return authors


def _extract_tags(meta: dict[str, Any]) -> list[str]:
    """Deduplicate and normalize article tags/keywords."""
    raw: list[str] = []
    for key in ("article:tag", "RTVE.tags_libres", "keywords"):
        val = meta.get(key)
        if isinstance(val, list):
            raw.extend(str(v) for v in val if v)
        elif isinstance(val, str) and val.strip():
            raw.extend(val.split(","))

    tags: list[str] = []
    seen_lower: set[str] = set()
    for item in raw:
        cleaned = _clean_text(item).strip("_")
        if cleaned and cleaned.lower() not in seen_lower:
            seen_lower.add(cleaned.lower())
            tags.append(cleaned)
    return tags


def _extract_section(
    meta: dict[str, Any], url: str, media_key: str, source_global_urls: list[str]
) -> str | None:
    """Extract editorial section from metadata, article URL path, or discovery URL."""
    for key in ("article:section", "category", "content:section"):
        val = _first_str(meta.get(key))
        if val:
            return val

    parts = [p for p in urlparse(url).path.split("/") if p]
    if media_key == "eitb" and len(parts) >= 2:
        return parts[1]
    if media_key in ("antena3", "telecinco", "lacuatro") and len(parts) >= 2:
        return parts[1]
    if parts and parts[0] != "-":
        return parts[0]

    # Fallback for g24.gal/-/slug: infer from most specific discovery global URL
    specific_paths = [
        urlparse(g).path.strip("/") for g in source_global_urls if urlparse(g).path.strip("/")
    ]
    if specific_paths:
        specific_paths.sort(key=len, reverse=True)
        return specific_paths[0]
    return None


def infer_topic(
    section: str | None, url: str, source_global_urls: list[str], tags: list[str]
) -> str:
    """Map outlet-specific sections into a unified RAG topic taxonomy."""
    candidates: list[str] = []
    if section:
        candidates.append(section.lower())
    candidates.append(urlparse(url).path.lower())

    # Prefer specific section URLs over homepage URLs when inferring from discovery
    for g_url in sorted(source_global_urls, key=len, reverse=True):
        path = urlparse(g_url).path.strip("/").lower()
        if path and path not in ("noticias", "es", "informativos/noticias-cuatro/noticias"):
            candidates.append(path)

    candidates.extend(t.lower() for t in tags[:6])
    haystack = " ".join(candidates)

    for topic, needles in _TOPIC_KEYWORDS:
        if any(needle in haystack for needle in needles):
            return topic
    return "actualidad"


def _extract_dates(
    meta: dict[str, Any], url: str, media_key: str, markdown: str
) -> tuple[str | None, str | None]:
    """Extract ``(published_at, modified_at)`` handling outlet-specific quirks."""
    modified = _first_str(meta.get("modifiedTime")) or _first_str(meta.get("article:modified_time"))

    # RTVE puts placeholder 23:59:00 in article:published_time/DC.date.issued;
    # its real timestamp lives in `date` / `og:updated_time` / `last-modified`.
    if media_key == "rtve":
        published = (
            _first_str(meta.get("date"))
            or _first_str(meta.get("og:updated_time"))
            or _first_str(meta.get("publishedTime"))
        )
        return published, modified

    published = (
        _first_str(meta.get("publishedTime"))
        or _first_str(meta.get("article:published_time"))
        or _first_str(meta.get("og:article:published_time"))
        or _first_str(meta.get("DC.date.issued"))
        or _first_str(meta.get("date"))
    )

    if not published and media_key == "eitb":
        m_url = re.search(r"/(\d{4})/(\d{2})/(\d{2})/", url)
        if m_url:
            y, mo, d = m_url.groups()
            m_time = re.search(r"\b(\d{2}):(\d{2})\b", markdown[:4000])
            published = f"{y}-{mo}-{d}T{m_time.group(1)}:{m_time.group(2)}:00" if m_time else f"{y}-{mo}-{d}"

    if not published and media_key == "g24":
        m_pub = re.search(r"G24\.gal\s+(\d{2})/(\d{2})/(\d{4})\s+(\d{2}):(\d{2})", markdown[:4000])
        if m_pub:
            d, mo, y, hh, mm = m_pub.groups()
            published = f"{y}-{mo}-{d}T{hh}:{mm}:00"
        m_mod = re.search(
            r"Última actualización\s+(\d{2})/(\d{2})/(\d{4})\s+(\d{2}):(\d{2})",
            markdown[:4000],
        )
        if m_mod and not modified:
            d, mo, y, hh, mm = m_mod.groups()
            modified = f"{y}-{mo}-{d}T{hh}:{mm}:00"

    if not published and media_key == "lacuatro":
        m_c = re.search(
            r"Noticias Cuatro\s*(\d{1,2})\s+([a-záéíóú]+)\s+(\d{4})",
            markdown[:4000],
            re.I,
        )
        if m_c:
            day = int(m_c.group(1))
            month = _SPANISH_MONTHS.get(m_c.group(2).lower())
            year = int(m_c.group(3))
            if month:
                published = f"{year:04d}-{month:02d}-{day:02d}"

    return published, modified


def clean_markdown_noise(markdown: str, media_key: str) -> str:
    """Remove repetitive cookie consent walls and tracking pixels from markdown."""
    text = markdown.strip()

    cookie_markers = (
        r"^En Atresmedia, nos preocupamos por tu privacidad.*?Aceptar y continuar\s*",
        r"^CONECTA5 TELECINCO S\.A\.U: Información sobre el uso de Cookies.*?Aceptar y Continuar\s*",
        r"^!\[Logo\]\(https://www\.publico\.es/bundles/appcms/images/logo/logo\.png\).*?Acepta y navega gratis\s*",
    )
    for pat in cookie_markers:
        text = re.sub(pat, "", text, flags=re.S)

    text = re.sub(r"!\[\]\(<Base64-Image-Removed>\)\s*", "", text)
    if media_key == "diario_publico":
        text = re.sub(r"!\[\]\(https://www\.publico\.es/track/pageviews/[^)]+\)\s*", "", text)

    return text.strip()


def normalize_article(
    scrape_data: dict[str, Any],
    *,
    requested_url: str,
    media_key: str,
    source_global_urls: list[str],
    scraped_at: str,
) -> dict[str, Any]:
    """Extract normalized, RAG-ready fields from a Firecrawl article scrape."""
    meta = scrape_data.get("metadata", {}) or {}
    raw_markdown = scrape_data.get("markdown", "") or ""
    cfg = get_media_config(requested_url)

    canonical = canonicalize_url(
        _first_str(meta.get("ogUrl")) or _first_str(meta.get("url")) or requested_url
    )

    title = _first_str(meta.get("ogTitle")) or _first_str(meta.get("title")) or ""
    if cfg and cfg.title_suffix_regex:
        title = cfg.title_suffix_regex.sub("", title).strip()

    description = _first_str(meta.get("ogDescription")) or _first_str(meta.get("description"))
    published_at, modified_at = _extract_dates(meta, canonical, media_key, raw_markdown)
    authors = _extract_authors(meta, media_key, raw_markdown)
    tags = _extract_tags(meta)
    section = _extract_section(meta, canonical, media_key, source_global_urls)
    topic = infer_topic(section, canonical, source_global_urls, tags)

    lang_raw = _first_str(meta.get("language")) or _first_str(meta.get("lang"))
    language = (lang_raw.split("-")[0].lower() if lang_raw else None) or (
        cfg.default_language if cfg else "es"
    )

    cleaned_md = clean_markdown_noise(raw_markdown, media_key)
    sources_sorted = sorted(set(source_global_urls))

    return {
        "article_id": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16],
        "media": media_key,
        "topic": topic,
        "section": section,
        "title": title,
        "description": description,
        "url": canonical,
        "author": authors,
        "published_at": published_at,
        "modified_at": modified_at,
        "scraped_at": scraped_at,
        "language": language,
        "tags": tags,
        "source_global_urls": sources_sorted,
        "image_url": _first_str(meta.get("ogImage")) or _first_str(meta.get("og:image")),
        "markdown": cleaned_md,
    }


def make_article_slug(record: dict[str, Any], max_len: int = 80) -> str:
    """Build a safe, readable filename slug from the article title or URL."""
    base = record.get("title") or urlparse(record["url"]).path.rsplit("/", 1)[-1]
    slug = re.sub(r"[^a-zA-Z0-9áéíóúüñÁÉÍÓÚÜÑ_-]+", "-", base).strip("-").lower()
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "article"


def format_article_markdown(record: dict[str, Any]) -> str:
    """Render an article record as Markdown with YAML frontmatter for RAG ingestion."""
    frontmatter = {
        "article_id": record["article_id"],
        "media": record["media"],
        "topic": record["topic"],
        "section": record["section"],
        "title": record["title"],
        "description": record["description"],
        "url": record["url"],
        "author": record["author"],
        "published_at": record["published_at"],
        "modified_at": record["modified_at"],
        "scraped_at": record["scraped_at"],
        "language": record["language"],
        "tags": record["tags"],
        "source_global_urls": record["source_global_urls"],
        "image_url": record["image_url"],
    }
    yaml_block = yaml.safe_dump(
        frontmatter,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=1000,
    ).strip()

    title_heading = f"# {record['title']}\n\n" if record.get("title") else ""
    body = (record.get("markdown") or "").strip()
    return f"---\n{yaml_block}\n---\n\n{title_heading}{body}\n"


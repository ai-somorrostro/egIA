"""Per-media URL filtering, topic classification, and Markdown+metadata normalization.

Every pattern here was derived from inspecting live Firecrawl ``/v2/crawl``
and ``/v2/scrape`` outputs across all 50 global URLs in ``data/url.txt``.
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import unquote, urlparse, urlunparse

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
        "athletic",
        "bazar",
        "bc",
        "bebes",
        "black-friday",
        "branded",
        "branded-content",
        "carretera-y-manta",
        "casa-real",
        "chollos",
        "ciclismo",
        "cine",
        "cinemania",
        "compras",
        "comunidad",
        "cool",
        "cp",
        "cultura",
        "culturas",
        "cupones",
        "curiosidades",
        "curioso",
        "de-tiendas",
        "deportes",
        "descuentos",
        "diariomadridista",
        "eguraldia",
        "el-tiempo",
        "en-ruta",
        "escaparate",
        "estilo-de-vida",
        "eventos",
        "famosos",
        "formula1",
        "futbol",
        "gastronomia",
        "gente",
        "gonzoo",
        "happyfm",
        "historia",
        "horoscopo",
        "howto",
        "juegos",
        "la-buena-vida",
        "la-lectura",
        "lifestyle",
        "literatura",
        "loc",
        "loteria",
        "loterias",
        "mascotas",
        "metropoli",
        "mira",
        "moda",
        "motociclismo",
        "motor",
        "mundial",
        "musica",
        "naturaleza",
        "ofertas-descuentos",
        "ofertas-regalos",
        "okclub",
        "okgreen",
        "okplanes",
        "okshopping",
        "papel",
        "pasatiempos",
        "podcast",
        "podcasts",
        "programacion-tv",
        "psicologia-y-mente",
        "public",  # Catalan mirror edition on publico.es
        "recetas",
        "religion",
        "restaurantes",
        "santoral",
        "series",
        "startinnova",
        "teatro",
        "television",
        "tenis",
        "theluxonomist",
        "toros",
        "trailer",
        "uestudio",
        "uwu",
        "vertele",
        "viajes",
        "videojuegos",
        "virales",
        "yo-animal",
        "yodona",
    }
)

# Exact cookie-wall / consent modal selectors safe to strip at DOM level in Firecrawl
DEFAULT_EXCLUDE_TAGS: tuple[str, ...] = (
    "#didomi-host",
    "#didomi-popup",
    ".didomi-popup-container",
    "#pmConsentWall",
)

# Canonical topic taxonomy for cross-outlet RAG comparison
_TOPIC_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("opinion", ("opinion", "opinión", "blogs_opinion", "tremending")),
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
            "vivienda",
            "inflacion",
            "inflación",
            "hipoteca",
            "pensiones",
            "empleo",
            "consumo",
        ),
    ),
    (
        "ciencia_tecnologia",
        (
            "ciencia-y-tecnologia",
            "ciencia-e-tecnoloxía",
            "ciencia-e-tecnoloxia",
            "tecnologia-consumo",
            "tecnologia",
            "tecnología",
            "ciencia",
            "ciencias",
            "ikusmiran",
            "inteligencia artificial",
            "ciberseguridad",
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
            "consumoclaro",
            "desalambre",
            "natalidad",
            "dependencia",
            "violencia machista",
            "transporte",
            "clima",
        ),
    ),
    ("internacional", ("internacional", "mundo")),
    (
        "politica_nacional",
        (
            "politica",
            "política",
            "memoria-publica",
            "investigacion",
            "partidos",
            "gobierno",
            "tribunales",
            "congreso",
            "senado",
            "elecciones",
        ),
    ),
)

# Broad geographic desks only become politica_nacional when no specific topic matches tags/URL
_GEOGRAPHIC_POLITICAL_DESKS: tuple[str, ...] = (
    "nacional",
    "espana",
    "españa",
    "madrid",
    "cataluna",
    "catalunya",
    "andalucia",
    "galicia",
    "euskadi",
    "pais-vasco",
    "bizkaia",
    "alava",
    "gipuzkoa",
    "valencia",
    "comunidad-valenciana",
    "comunitat-valenciana",
    "aragon",
    "asturias",
    "baleares",
    "canarias",
    "cantabria",
    "castilla-la-mancha",
    "castilla-mancha",
    "castilla-y-leon",
    "castilla-leon",
    "ceuta",
    "extremadura",
    "larioja",
    "melilla",
    "murcia",
    "navarra",
    "barcelona",
)


@dataclass(frozen=True)
class MediaConfig:
    """Configuration defining how to detect, scrape, and normalize articles for one outlet."""

    key: str
    domain: str
    article_regex: re.Pattern[str]
    excluded_sections: frozenset[str] = DEFAULT_EXCLUDED_SECTIONS
    title_suffix_regex: re.Pattern[str] | None = None
    default_language: str = "es"
    only_main_content: bool = True
    include_tags: tuple[str, ...] = ()
    exclude_tags: tuple[str, ...] = DEFAULT_EXCLUDE_TAGS
    wait_for: int | None = None
    min_delay_seconds: float = 0.5
    headers: tuple[tuple[str, str], ...] = ()


_ELPAIS_CONFIG = MediaConfig(
    key="elpais",
    domain="elpais.com",
    article_regex=re.compile(
        r"^https?://(?:www\.)?elpais\.com/"
        r"(?!autor/|hemeroteca/|noticias/|especiales/|videos/|fotos/|suscripciones/|info/)"
        r".+/\d{4}-\d{2}-\d{2}/[^/]+\.html$"
    ),
    title_suffix_regex=re.compile(r"(?:\s*\|\s*[^|]+)*\s*\|\s*EL PA[ÍI]S\s*$", re.I),
    include_tags=("article",),
    wait_for=2000,
    min_delay_seconds=2.5,
    headers=(("Accept-Language", "es-ES,es;q=0.9,en;q=0.8"),),
)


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
    "www.elcorreo.com": MediaConfig(
        key="elcorreo",
        domain="www.elcorreo.com",
        article_regex=re.compile(
            r"^https?://www\.elcorreo\.com/"
            r"(?!temas/|estaticos/|fotos/|videos/|autor/|servicios/)"
            r".+-\d{14}-nt(?:vo|rc)?\.html$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*El Correo\s*$", re.I),
    ),
    "elpais.com": _ELPAIS_CONFIG,
    "www.elpais.com": _ELPAIS_CONFIG,
    "www.elmundo.es": MediaConfig(
        key="elmundo",
        domain="www.elmundo.es",
        article_regex=re.compile(
            r"^https?://www\.elmundo\.es/"
            r"(?!suscripciones/|loterias/|television/programacion-tv/|autor/|temas/)"
            r".+/\d{4}/\d{2}/\d{2}/[0-9a-f]+(?:-directo)?\.html$"
        ),
        title_suffix_regex=re.compile(
            r"(?:\s*\|\s*[^|]+)?\s*\|\s*(?:EL MUNDO|Editorial|Elecciones generales \d{4})\s*$",
            re.I,
        ),
    ),
    "www.larazon.es": MediaConfig(
        key="larazon",
        domain="www.larazon.es",
        article_regex=re.compile(
            r"^https?://www\.larazon\.es/"
            r"(?!tags/|autores/|estaticos/|buscador/|login/)"
            r".+_[0-9]{8}[0-9a-f]+\.html$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*LA RAZ[ÓO]N\s*$", re.I),
    ),
    "www.eldiario.es": MediaConfig(
        key="eldiario",
        domain="www.eldiario.es",
        article_regex=re.compile(
            r"^https?://www\.eldiario\.es/"
            r"(?!juegos/|redaccion/|autores/|temas/|especiales/)"
            r"(?!.+_131_\d+\.html$)"
            r".+_\d+_\d+\.html$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*elDiario\.es\s*$", re.I),
        include_tags=("main", "article"),
    ),
    "okdiario.com": MediaConfig(
        key="okdiario",
        domain="okdiario.com",
        article_regex=re.compile(
            r"^https?://okdiario\.com/"
            r"(?!noticias/|tags/|autor/|autores/|archivos/|wp-|diariomadridista/|sitemaps/)"
            r".+-\d{6,}$"
        ),
        title_suffix_regex=re.compile(r"\s*\|\s*OKDIARIO\s*$", re.I),
        only_main_content=False,
        include_tags=("article",),
        exclude_tags=DEFAULT_EXCLUDE_TAGS + ("aside", "#comments", ".comments"),
    ),
}


def get_media_config(url: str) -> MediaConfig | None:
    """Return the :class:`MediaConfig` matching the URL's host, or None."""
    netloc = urlparse(url).netloc.lower()
    return MEDIA_CONFIGS.get(netloc)


_NON_EDITORIAL_URL_SLUG_RE = re.compile(
    r"(?:^|/)(?:aviso-legal|politica-(?:de-)?privacidad|politica-(?:de-)?cookies|"
    r"condiciones-generales|terminos-y-condiciones|proteccion-de-datos|mapa-web|"
    r"quienes-somos|contacto|las-mejores-vinetas|vineta-[a-z0-9-]+|"
    r"los-\d+-chollos|ultimo-dia-de-black-friday)(?:[_/-]|$)",
    re.I,
)


def canonicalize_url(url: str) -> str:
    """Strip fragments and tracking query parameters from a URL."""
    parsed = urlparse(url.strip())
    netloc = parsed.netloc.lower()
    if netloc == "www.elpais.com":
        netloc = "elpais.com"
    return urlunparse((parsed.scheme, netloc, parsed.path, "", "", ""))


def is_article_url(url: str, *, include_all_sections: bool = False) -> tuple[bool, str | None]:
    """Return ``(True, media_key)`` if ``url`` is an editorial news article URL."""
    clean = canonicalize_url(url)
    cfg = get_media_config(clean)
    if cfg is None:
        return False, None

    if not cfg.article_regex.match(clean):
        return False, None

    if not include_all_sections:
        path = urlparse(clean).path
        if _NON_EDITORIAL_URL_SLUG_RE.search(path):
            return False, None
        if cfg.excluded_sections:
            parts = [p.lower() for p in path.split("/") if p]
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


_MARKDOWN_AUTHOR_PATTERNS: dict[str, re.Pattern[str]] = {
    "telecinco": re.compile(r"\[([^\]]+)\]\(https://www\.telecinco\.es/autores/[^)]+\)"),
    "larazon": re.compile(r"\[([^\]]+)\]\(https://www\.larazon\.es/autor(?:es)?/[^)]+\)"),
    "okdiario": re.compile(r"\[([^\]]+)\]\(https://okdiario\.com/autor/[^)]+\)"),
    "elmundo": re.compile(r"\[([^\]]+)\]\(https://www\.elmundo\.es/autor/[^)]+\)"),
}

_DEFAULT_OUTLET_AUTHORS: dict[str, str] = {
    "lacuatro": "Noticias Cuatro",
    "g24": "G24.gal",
    "okdiario": "OKDIARIO",
}

_LOREM_PLACEHOLDER = frozenset({"lorem", "ipsum", "dolor", "sit", "amett", "amet", "consectetuer", "adipiscing", "elit", "sed"})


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
        if cand.strip().lower().startswith(("http://", "https://")):
            continue
        for part in re.split(r"[,;/|]+", cand):
            cleaned = _clean_text(part)
            if cleaned and cleaned not in authors:
                authors.append(cleaned)

    if not authors and media_key in _MARKDOWN_AUTHOR_PATTERNS:
        header_slice = markdown.split("Más Noticias", 1)[0][:2500]
        for match in _MARKDOWN_AUTHOR_PATTERNS[media_key].finditer(header_slice):
            name = _clean_text(match.group(1))
            if name and name not in authors:
                authors.append(name)

    if not authors and media_key == "g24":
        m_g24 = re.search(
            r"(?m)^([^\n]{1,80}?)\s+\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}"
            r"(?:\s+Última actualización|\s*$)",
            markdown[:6000],
        )
        if m_g24:
            cand = _clean_text(m_g24.group(1))
            if cand and cand.lower() not in ("g24.gal", "última actualización"):
                for part in re.split(r"[,;/|]+", cand):
                    cleaned = _clean_text(part)
                    if cleaned and cleaned not in authors:
                        authors.append(cleaned)

    if not authors and media_key in _DEFAULT_OUTLET_AUTHORS:
        authors.append(_DEFAULT_OUTLET_AUTHORS[media_key])

    return authors


def _extract_tags(meta: dict[str, Any]) -> list[str]:
    """Deduplicate and normalize article tags/keywords."""
    raw: list[str] = []
    for key in ("article:tag", "RTVE.tags_libres", "keywords"):
        val = meta.get(key)
        if isinstance(val, list):
            items = [str(v) for v in val if v]
        elif isinstance(val, str) and val.strip():
            items = val.split(",")
        else:
            continue

        if key == "keywords":
            lowered = {_clean_text(i).lower() for i in items if i}
            if {"lorem", "ipsum"}.issubset(lowered) and lowered.issubset(_LOREM_PLACEHOLDER):
                continue
        raw.extend(items)

    tags: list[str] = []
    seen_lower: set[str] = set()
    for item in raw:
        cleaned = _clean_text(item).strip("_")
        if cleaned and cleaned.lower() not in seen_lower:
            seen_lower.add(cleaned.lower())
            tags.append(cleaned)
    return tags


def _extract_section(
    meta: dict[str, Any],
    url: str,
    media_key: str,
    source_global_urls: list[str],
    markdown: str = "",
) -> str | None:
    """Extract editorial section from metadata, article URL path, or discovery URL."""
    for key in ("article:section", "category", "content:section"):
        val = _first_str(meta.get(key))
        if val:
            return val

    if media_key == "g24" and markdown:
        if re.search(r"(?m)^#{2,4}\s*OPINI[ÓO]N\s*$", markdown[:4000]):
            return "Opinión"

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


def _has_keyword(haystack: str, needle: str) -> bool:
    return bool(
        re.search(rf"(?<![a-z0-9áéíóúüñ]){re.escape(needle)}(?![a-z0-9áéíóúüñ])", haystack)
    )


def _match_topic(haystack: str) -> str | None:
    for topic, needles in _TOPIC_KEYWORDS:
        if any(_has_keyword(haystack, needle) for needle in needles):
            return topic
    return None


def _is_geographic_desk(haystack: str) -> bool:
    return any(_has_keyword(haystack, desk) for desk in _GEOGRAPHIC_POLITICAL_DESKS)


def infer_topic(
    section: str | None, url: str, source_global_urls: list[str], tags: list[str]
) -> str:
    """Map outlet-specific sections and tags into a unified RAG topic taxonomy."""
    section_lower = section.lower() if section else ""
    if section_lower:
        matched_section = _match_topic(section_lower)
        # Specific editorial desks (opinion, economia, sociedad, internacional, ciencia, politica)
        # take precedence over tags; broad geographic desks (Nacional, España, Madrid, Euskadi...)
        # let specific tags/URL sub-paths override when present.
        if matched_section:
            return matched_section

    candidates: list[str] = [unquote(urlparse(url).path).lower()]

    # Prefer specific section URLs over homepage URLs when inferring from discovery
    for g_url in sorted(source_global_urls, key=len, reverse=True):
        path = unquote(urlparse(g_url).path).strip("/").lower()
        if path and path not in ("noticias", "es", "informativos/noticias-cuatro/noticias"):
            candidates.append(path)

    candidates.extend(t.lower() for t in tags[:8])
    combined = " ".join(candidates)
    matched_combined = _match_topic(combined)
    if matched_combined:
        return matched_combined

    if (section_lower and _is_geographic_desk(section_lower)) or _is_geographic_desk(combined):
        return "politica_nacional"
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
        header_slice = markdown[:6000]
        m_pub = re.search(
            r"(?m)^(?:[^\n]{1,100}?\s+)?(\d{2})/(\d{2})/(\d{4})\s+(\d{2}):(\d{2})"
            r"(?:\s+Última actualización|\s*$)",
            header_slice,
        )
        if m_pub:
            d, mo, y, hh, mm = m_pub.groups()
            published = f"{y}-{mo}-{d}T{hh}:{mm}:00"
        m_mod = re.search(
            r"Última actualización\s+(\d{2})/(\d{2})/(\d{4})\s+(\d{2}):(\d{2})",
            header_slice,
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


_COOKIE_WALL_PATTERNS: tuple[str, ...] = (
    r"^En Atresmedia, nos preocupamos por tu privacidad.*?Aceptar y continuar\s*",
    r"^CONECTA5 TELECINCO S\.A\.U: Información sobre el uso de Cookies.*?Aceptar y Continuar\s*",
    r"^!\[Logo\]\(https://www\.publico\.es/bundles/appcms/images/logo/logo\.png\).*?Acepta y navega gratis\s*",
    r"^Configura tu navegación.*?Aceptar y continuar\s*",
    r"^!\[Logo\]\(https://e\d+-elmundo\.uecdn\.es/em/didomi/[^)]+\).*?ConfigurationAccept\s*",
    r"^With your agreement, we and \[our \d+ partners\].*?Learn More →Disagree and closeAgree and close\s*",
    r"^#{1,6}\s*Choose how to navigate on elDiario\.es.*?Learn More →Accept cookies\s*",
    r"^!\[EL PAÍS\]\([^)]+\)\s*It offers the following browsing modes.*?(?:Accept and continue|Aceptar y continuar|Reject and subscribe)\s*",
)

_FOOTER_CUTOFF_PATTERNS: dict[str, re.Pattern[str]] = {
    "elcorreo": re.compile(
        r"\n(?:\*\s+Temas\b|\d+\s+comentarios\b|Reportar un error\b|"
        r"Esta funcionalidad es exclusiva para usuarios registrados|¿Ya tienes una suscripción\?)"
    ),
    "elmundo": re.compile(
        r"\n(?:###\s*\*\*\d+\*\*\s*Comentarios\b|Iniciar sesión para participar\b|"
        r"\[(?:Volver a la noticia|Comentarios:)[^\]]*\]\([^)]+\))"
    ),
    "larazon": re.compile(
        r"\n(?:\d+\s+Ver comentarios\b|\[Accede a tu cuenta para comentar\]\(|\[Noticias destacadas\]\()"
    ),
    "eldiario": re.compile(
        r"\n(?:Etiquetas\s*\n|He visto un error\b|Únete a la conversación\b)"
    ),
    "okdiario": re.compile(
        r"\n(?:\*\s+###\s+Temas:|###\s+Lo último en\b|###\s+Últimas noticias\b)"
    ),
}


def clean_markdown_noise(markdown: str, media_key: str) -> str:
    """Remove cookie consent walls, tracking pixels, skip-links, and trailing boilerplate."""
    text = markdown.strip()

    for pat in _COOKIE_WALL_PATTERNS:
        text = re.sub(pat, "", text, flags=re.S)

    # Remove skip-to-content links and tracking pixels
    text = re.sub(
        r"^\[(?:Saltar al contenido|Saltar al contenido principal|Ir al contenido)\]\([^)]+\)\s*",
        "",
        text,
    )
    text = re.sub(r"!\[\]\(<Base64-Image-Removed>\)\s*", "", text)
    text = re.sub(r"!\[\]\(https://pixelcounter\.elmundo\.es/[^)]+\)\s*", "", text)
    text = re.sub(r"!\[stats\]\(https://eldiario\.st\.bitban\.com/[^)]+\)\s*", "", text)
    if media_key == "diario_publico":
        text = re.sub(r"!\[\]\(https://www\.publico\.es/track/pageviews/[^)]+\)\s*", "", text)

    if media_key == "elcorreo":
        text = re.sub(r"^Accede sin límites\s*\[Suscríbete\]\([^)]+\)\s*", "", text)
        text = re.sub(r"\[!\[App móvil\]\([^)]+\)[^\]]*\]\(intent://[^)]+\)\s*", "", text)
    elif media_key == "eldiario":
        text = re.sub(
            r"Prioriza elDiario\.es en Google\s*Añade elDiario\.es como fuente preferida[^\n]*\s*",
            "",
            text,
        )
    elif media_key == "okdiario":
        text = re.sub(
            r"\[\]\(https://(?:www\.facebook\.com/sharer|twitter\.com/intent/tweet|"
            r"api\.whatsapp\.com|telegram\.me/share|okdiario\.com/[^)]+#)[^)]*\)\s*",
            "",
            text,
        )
    elif media_key == "elpais":
        text = re.sub(r'\[\]\(https://elpais\.com/[^)]+#\s*"Cerrar"\)\s*', "", text)

    cutoff = _FOOTER_CUTOFF_PATTERNS.get(media_key)
    if cutoff:
        m = cutoff.search(text)
        if m:
            text = text[: m.start()]

    return text.strip()


def _normalize_language(lang_raw: str | None, default_language: str) -> str:
    """Normalize a raw language tag to a Postgres-safe 2-letter ISO code."""
    if not lang_raw:
        return default_language
    primary = lang_raw.strip().replace("_", "-").split("-")[0].lower()
    if re.fullmatch(r"[a-z]{2}", primary):
        return primary
    return default_language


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

    cleaned_md = clean_markdown_noise(raw_markdown, media_key)

    title = _first_str(meta.get("ogTitle")) or _first_str(meta.get("title")) or ""
    if cfg and cfg.title_suffix_regex:
        title = cfg.title_suffix_regex.sub("", title).strip()
    if not title and cleaned_md:
        m_h1 = re.search(r"^#\s+(.+?)\s*$", cleaned_md, re.M)
        if m_h1:
            title = _clean_text(m_h1.group(1))
            if cfg and cfg.title_suffix_regex:
                title = cfg.title_suffix_regex.sub("", title).strip()

    description = _first_str(meta.get("ogDescription")) or _first_str(meta.get("description"))
    if description and media_key == "okdiario":
        description = re.sub(r"(?:…|\.\.\.)\s*Continuar leyendo.*$", "", description).strip()
    published_at, modified_at = _extract_dates(meta, canonical, media_key, raw_markdown)
    authors = _extract_authors(meta, media_key, raw_markdown)
    tags = _extract_tags(meta)
    section = _extract_section(
        meta, canonical, media_key, source_global_urls, markdown=raw_markdown
    )
    if section and len(section) > 128:
        section = section[:128].rstrip()
    topic = infer_topic(section, canonical, source_global_urls, tags)

    lang_raw = _first_str(meta.get("language")) or _first_str(meta.get("lang"))
    language = _normalize_language(lang_raw, cfg.default_language if cfg else "es")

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


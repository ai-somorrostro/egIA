-- egIA PostgreSQL Schema
-- Almacenamiento estructurado y persistente para noticias validadas/deduplicadas por Polars
-- y resultados de verificación (fact-checking) del asistente.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- 1. Catálogos normalizados
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS media_sources (
    media_id         SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug             VARCHAR(64)  NOT NULL UNIQUE,
    display_name     VARCHAR(128) NOT NULL,
    base_domain      VARCHAR(255),
    default_language VARCHAR(8)   NOT NULL DEFAULT 'es'
        CHECK (default_language ~ '^[a-z]{2}(-[a-z]{2})?$'),
    is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS topics (
    topic_id         SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug             VARCHAR(64)  NOT NULL UNIQUE,
    display_name     VARCHAR(128) NOT NULL
);

-- ---------------------------------------------------------------------------
-- 2. Tabla principal de artículos (post-Polars)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS articles (
    article_id       VARCHAR(64)  PRIMARY KEY,
    media_id         SMALLINT     NOT NULL REFERENCES media_sources (media_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    topic_id         SMALLINT     NOT NULL REFERENCES topics (topic_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    section          VARCHAR(128),
    title            TEXT         NOT NULL CHECK (btrim(title) <> ''),
    title_norm       TEXT         NOT NULL CHECK (btrim(title_norm) <> ''),
    description      TEXT,
    url              TEXT         NOT NULL UNIQUE CHECK (url ~ '^https?://'),
    language         VARCHAR(8)   NOT NULL DEFAULT 'es'
        CHECK (language ~ '^[a-z]{2}(-[a-z]{2})?$'),
    image_url        TEXT,
    source_origin    VARCHAR(16)  NOT NULL CHECK (source_origin IN ('scraped', 'seed_data')),
    source_path      TEXT         NOT NULL,
    body             TEXT         NOT NULL CHECK (btrim(body) <> ''),

    published_at_utc TIMESTAMPTZ,
    modified_at_utc  TIMESTAMPTZ,
    scraped_at_utc   TIMESTAMPTZ,
    cleaned_at_utc   TIMESTAMPTZ,

    published_date   DATE,
    published_year   SMALLINT     CHECK (published_year IS NULL OR published_year BETWEEN 1990 AND 2100),
    published_month  SMALLINT     CHECK (published_month IS NULL OR published_month BETWEEN 1 AND 12),

    word_count       INTEGER      NOT NULL CHECK (word_count >= 0),
    char_count       INTEGER      NOT NULL CHECK (char_count >= 0),
    paragraph_count  INTEGER      NOT NULL CHECK (paragraph_count >= 0),
    author_count     SMALLINT     NOT NULL DEFAULT 0 CHECK (author_count >= 0),
    tag_count        SMALLINT     NOT NULL DEFAULT 0 CHECK (tag_count >= 0),
    has_author       BOOLEAN      NOT NULL DEFAULT FALSE,
    has_tags         BOOLEAN      NOT NULL DEFAULT FALSE,

    -- Vector de búsqueda léxica ponderada en español (A: título, B: entradilla, C: cuerpo)
    search_vector    TSVECTOR GENERATED ALWAYS AS (
        setweight(to_tsvector('spanish', COALESCE(title, '')), 'A')
        || setweight(to_tsvector('spanish', COALESCE(description, '')), 'B')
        || setweight(to_tsvector('spanish', COALESCE(body, '')), 'C')
    ) STORED,

    ingested_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    -- Misma regla de deduplicación que ejecuta Polars: (media, title_norm) único
    CONSTRAINT uq_articles_media_title_norm UNIQUE (media_id, title_norm)
);

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at := NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_articles_updated_at ON articles;
CREATE TRIGGER trg_articles_updated_at
    BEFORE UPDATE ON articles
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. Entidades y relaciones N:M / 1:N derivadas de las listas de Polars
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS authors (
    author_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name             VARCHAR(255) NOT NULL CHECK (btrim(name) <> ''),
    name_norm        VARCHAR(255) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS article_authors (
    article_id       VARCHAR(64) NOT NULL REFERENCES articles (article_id) ON DELETE CASCADE,
    author_id        INTEGER     NOT NULL REFERENCES authors (author_id) ON DELETE CASCADE,
    author_order     SMALLINT    NOT NULL DEFAULT 1 CHECK (author_order >= 1),
    PRIMARY KEY (article_id, author_id)
);

CREATE TABLE IF NOT EXISTS tags (
    tag_id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name             VARCHAR(255) NOT NULL CHECK (btrim(name) <> ''),
    slug             VARCHAR(255) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS article_tags (
    article_id       VARCHAR(64) NOT NULL REFERENCES articles (article_id) ON DELETE CASCADE,
    tag_id           INTEGER     NOT NULL REFERENCES tags (tag_id) ON DELETE CASCADE,
    PRIMARY KEY (article_id, tag_id)
);

CREATE TABLE IF NOT EXISTS article_source_urls (
    article_id       VARCHAR(64) NOT NULL REFERENCES articles (article_id) ON DELETE CASCADE,
    global_url       TEXT        NOT NULL CHECK (global_url ~ '^https?://'),
    PRIMARY KEY (article_id, global_url)
);

-- ---------------------------------------------------------------------------
-- 4. Auditoría del pipeline y resultados de fact-checking
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ran_at_utc        TIMESTAMPTZ NOT NULL,
    source_parquet    TEXT,
    input_rows        INTEGER     NOT NULL CHECK (input_rows >= 0),
    filtered_rows     INTEGER     NOT NULL CHECK (filtered_rows >= 0),
    deduplicated_rows INTEGER     NOT NULL CHECK (deduplicated_rows >= 0),
    output_rows       INTEGER     NOT NULL CHECK (output_rows >= 0),
    upserted_rows     INTEGER     NOT NULL DEFAULT 0 CHECK (upserted_rows >= 0),
    duration_ms       INTEGER     CHECK (duration_ms IS NULL OR duration_ms >= 0),
    summary_json      JSONB,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fact_checks (
    fact_check_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    article_id       VARCHAR(64) REFERENCES articles (article_id) ON DELETE SET NULL,
    claim_text       TEXT         NOT NULL CHECK (btrim(claim_text) <> ''),
    verdict          VARCHAR(32)  NOT NULL
        CHECK (verdict IN ('true', 'mostly_true', 'mixed', 'mostly_false', 'false', 'unverified')),
    confidence       NUMERIC(4,3) CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    source_api       VARCHAR(128),
    explanation      TEXT,
    evidence_urls    JSONB        NOT NULL DEFAULT '[]'::jsonb,
    checked_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------------
-- 5. Índices para consultas eficientes
-- ---------------------------------------------------------------------------

-- Recuperación cronológica por medio o tema
CREATE INDEX IF NOT EXISTS idx_articles_media_published
    ON articles (media_id, published_at_utc DESC NULLS LAST);

CREATE INDEX IF NOT EXISTS idx_articles_topic_published
    ON articles (topic_id, published_at_utc DESC NULLS LAST);

-- Informe diario y rangos por fecha (índice parcial excluyendo nulos)
CREATE INDEX IF NOT EXISTS idx_articles_published_date
    ON articles (published_date DESC)
    WHERE published_date IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_articles_origin_published
    ON articles (source_origin, published_date DESC NULLS LAST);

-- Búsqueda full-text en español (agente buscando evidencia local)
CREATE INDEX IF NOT EXISTS idx_articles_search_vector
    ON articles USING GIN (search_vector);

-- Búsqueda difusa / similitud de titulares con trigramas
CREATE INDEX IF NOT EXISTS idx_articles_title_trgm
    ON articles USING GIN (title gin_trgm_ops);

-- Índices inversos en tablas puente N:M
CREATE INDEX IF NOT EXISTS idx_article_authors_author
    ON article_authors (author_id, article_id);

CREATE INDEX IF NOT EXISTS idx_article_tags_tag
    ON article_tags (tag_id, article_id);

-- Consultas de fact-checking y auditoría
CREATE INDEX IF NOT EXISTS idx_fact_checks_article
    ON fact_checks (article_id, checked_at DESC);

CREATE INDEX IF NOT EXISTS idx_fact_checks_verdict
    ON fact_checks (verdict, checked_at DESC);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_ran_at
    ON pipeline_runs (ran_at_utc DESC);

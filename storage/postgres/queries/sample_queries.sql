-- Consultas de demostración y verificación de rendimiento sobre el esquema PostgreSQL de egIA.
-- Ejecutar con: psql -U egia -d egia -f storage/postgres/queries/sample_queries.sql

-- 1. Búsqueda full-text en español para resolución de consultas del agente (usa índice GIN idx_articles_search_vector)
EXPLAIN (ANALYZE, BUFFERS)
WITH q AS (
    SELECT websearch_to_tsquery('spanish', 'vivienda desalojo') AS tsq
)
SELECT
    a.article_id,
    m.slug AS media,
    tp.slug AS topic,
    a.title,
    a.published_date,
    ts_rank_cd(a.search_vector, q.tsq) AS relevancia
FROM articles a
CROSS JOIN q
JOIN media_sources m ON m.media_id = a.media_id
JOIN topics tp ON tp.topic_id = a.topic_id
WHERE a.search_vector @@ q.tsq
ORDER BY relevancia DESC, a.published_at_utc DESC NULLS LAST
LIMIT 10;

-- 2. Búsqueda difusa por similitud de titular con trigramas (usa índice GIN idx_articles_title_trgm)
EXPLAIN (ANALYZE, BUFFERS)
SELECT
    a.article_id,
    m.slug AS media,
    a.title,
    ROUND(similarity(a.title, 'desalojo acampada vivienda')::numeric, 3) AS similitud
FROM articles a
JOIN media_sources m ON m.media_id = a.media_id
WHERE a.title % 'desalojo acampada vivienda'
ORDER BY similitud DESC
LIMIT 10;

-- 3. Informe diario: noticias del último día disponible ordenadas por fecha y medio (usa idx_articles_published_date)
EXPLAIN (ANALYZE, BUFFERS)
WITH ultimo_dia AS (
    SELECT MAX(published_date) AS fecha
    FROM articles
    WHERE published_date IS NOT NULL
)
SELECT
    a.published_date,
    m.slug AS media,
    tp.slug AS topic,
    a.article_id,
    a.title,
    a.word_count,
    a.url
FROM articles a
JOIN ultimo_dia u ON a.published_date = u.fecha
JOIN media_sources m ON m.media_id = a.media_id
JOIN topics tp ON tp.topic_id = a.topic_id
ORDER BY a.published_at_utc DESC NULLS LAST, m.slug
LIMIT 30;

-- 4. Agregación editorial por medio (equivalente persistente al resumen de Polars)
SELECT
    m.slug AS media,
    m.display_name,
    COUNT(a.article_id) AS total_articulos,
    SUM(a.word_count) AS total_palabras,
    ROUND(AVG(a.word_count)::numeric, 1) AS media_palabras,
    MIN(a.published_date) AS primera_fecha,
    MAX(a.published_date) AS ultima_fecha
FROM media_sources m
JOIN articles a ON a.media_id = m.media_id
GROUP BY m.media_id, m.slug, m.display_name
ORDER BY total_articulos DESC;

-- 5. Distribución por temática y origen (scraped vs seed_data)
SELECT
    tp.slug AS topic,
    a.source_origin,
    COUNT(*) AS articulos,
    ROUND(AVG(a.word_count)::numeric, 1) AS media_palabras
FROM articles a
JOIN topics tp ON tp.topic_id = a.topic_id
GROUP BY tp.slug, a.source_origin
ORDER BY articulos DESC, tp.slug;

-- 6. Top 15 etiquetas más frecuentes en política nacional (usa idx_article_tags_tag)
SELECT
    tg.slug,
    tg.name,
    COUNT(DISTINCT atg.article_id) AS articulos
FROM tags tg
JOIN article_tags atg ON atg.tag_id = tg.tag_id
JOIN articles a ON a.article_id = atg.article_id
JOIN topics tp ON tp.topic_id = a.topic_id
WHERE tp.slug = 'politica_nacional'
GROUP BY tg.tag_id, tg.slug, tg.name
ORDER BY articulos DESC, tg.slug
LIMIT 15;

-- 7. Top 15 autores por volumen de publicaciones y extensión media (usa idx_article_authors_author)
SELECT
    au.name,
    COUNT(DISTINCT aa.article_id) AS articulos,
    ROUND(AVG(a.word_count)::numeric, 1) AS media_palabras
FROM authors au
JOIN article_authors aa ON aa.author_id = au.author_id
JOIN articles a ON a.article_id = aa.article_id
GROUP BY au.author_id, au.name
ORDER BY articulos DESC, au.name
LIMIT 15;

-- 8. Trazabilidad de artículos y verificaciones de fact-checking (usa idx_fact_checks_article)
SELECT
    a.article_id,
    m.slug AS media,
    a.title,
    fc.verdict,
    fc.confidence,
    fc.source_api,
    fc.checked_at
FROM articles a
JOIN media_sources m ON m.media_id = a.media_id
LEFT JOIN fact_checks fc ON fc.article_id = a.article_id
ORDER BY fc.checked_at DESC NULLS LAST, a.published_at_utc DESC NULLS LAST
LIMIT 20;

-- 9. Auditoría de ejecuciones del pipeline Prefect + Polars + PostgreSQL
SELECT
    run_id,
    ran_at_utc,
    input_rows,
    filtered_rows,
    deduplicated_rows,
    output_rows,
    upserted_rows,
    duration_ms
FROM pipeline_runs
ORDER BY ran_at_utc DESC
LIMIT 10;

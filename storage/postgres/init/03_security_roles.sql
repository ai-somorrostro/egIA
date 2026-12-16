-- egIA PostgreSQL least-privilege read-only role for chatbot / API queries
-- Garantiza que el usuario lector solo pueda consultar datos publicados (SELECT),
-- sin permisos de inserción, actualización ni borrado sobre el corpus.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'egia_reader') THEN
        CREATE ROLE egia_reader NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO egia_reader;

GRANT SELECT ON TABLE
    media_sources,
    topics,
    articles,
    authors,
    article_authors,
    tags,
    article_tags,
    article_source_urls,
    fact_checks
TO egia_reader;

REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE
    media_sources,
    topics,
    articles,
    authors,
    article_authors,
    tags,
    article_tags,
    article_source_urls,
    fact_checks
FROM egia_reader;

-- Catálogos iniciales alineados con ingest/sources/media_registry.py

INSERT INTO media_sources (slug, display_name, base_domain, default_language)
VALUES
    ('20minutos', '20minutos', 'www.20minutos.es', 'es'),
    ('antena3', 'Antena 3 Noticias', 'www.antena3.com', 'es'),
    ('diario_publico', 'Público', 'www.publico.es', 'es'),
    ('eitb', 'EITB / Orain', 'orain.eus', 'es'),
    ('elcorreo', 'El Correo', 'www.elcorreo.com', 'es'),
    ('eldiario', 'elDiario.es', 'www.eldiario.es', 'es'),
    ('elmundo', 'El Mundo', 'www.elmundo.es', 'es'),
    ('elpais', 'El País', 'elpais.com', 'es'),
    ('g24', 'G24 (TVG)', 'www.g24.gal', 'gl'),
    ('lacuatro', 'Noticias Cuatro', 'www.mediasetinfinity.es', 'es'),
    ('larazon', 'La Razón', 'www.larazon.es', 'es'),
    ('okdiario', 'OKDIARIO', 'okdiario.com', 'es'),
    ('rtve', 'RTVE Noticias', 'www.rtve.es', 'es'),
    ('telecinco', 'Informativos Telecinco', 'www.telecinco.es', 'es')
ON CONFLICT (slug) DO NOTHING;

INSERT INTO topics (slug, display_name)
VALUES
    ('actualidad', 'Actualidad'),
    ('politica_nacional', 'Política Nacional'),
    ('internacional', 'Internacional'),
    ('economia', 'Economía'),
    ('sociedad', 'Sociedad'),
    ('ciencia_tecnologia', 'Ciencia y Tecnología'),
    ('opinion', 'Opinión')
ON CONFLICT (slug) DO NOTHING;

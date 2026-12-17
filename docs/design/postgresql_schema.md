# Diseño de Almacenamiento en PostgreSQL (`egia`)

Almacenamiento relacional persistente para los artículos ya normalizados, filtrados y deduplicados por Polars ([`pipeline/processing/polars_pipeline.py`](../../pipeline/processing/polars_pipeline.py)), junto con las tablas de auditoría del pipeline y resultados de *fact-checking* descritos en [`docs/bases_del_proyecto.md`](../bases_del_proyecto.md).

## 1. Infraestructura Docker

- **Imagen propia**: [`docker/postgres/Dockerfile`](../../docker/postgres/Dockerfile) construye `egia-postgres:16` a partir de `postgres:16-alpine` con los scripts de inicialización integrados (`01_schema.sql` y `02_seed_catalogs.sql`).
- **Despliegue en nodo `kibana` (`<KIBANA_HOST>`)**: [`docker/postgres/docker-compose.yml`](../../docker/postgres/docker-compose.yml) ejecuta `egia-postgres` con `network_mode: host`, puerto `5432` (configurable vía `EGIA_POSTGRES_PORT`) y volumen persistente `egia-postgres-data:/var/lib/postgresql/data` (separado de `nuq-postgres`, que permanece en el nodo GPU exclusivamente para la cola interna de Firecrawl).
- **Inicialización automática**: incluye en `/docker-entrypoint-initdb.d/`:
  - [`01_schema.sql`](../../storage/postgres/init/01_schema.sql): extensión `pg_trgm`, tablas, claves, restricciones, columna generada `search_vector`, trigger `set_updated_at` e índices.
  - [`02_seed_catalogs.sql`](../../storage/postgres/init/02_seed_catalogs.sql): catálogos iniciales de los 14 medios y 7 temáticas.
  - <mark>[`03_security_roles.sql`](../../storage/postgres/init/03_security_roles.sql): rol de mínimo privilegio y solo lectura `egia_reader` (`SELECT` sobre las 9 tablas de corpus y *fact-checks*, sin permisos de escritura) para aislar las consultas de la API/chatbot.</mark>

## 2. Diagrama Entidad-Relación

```mermaid
erDiagram
    media_sources ||--o{ articles : "publica"
    topics ||--o{ articles : "clasifica"
    articles ||--o{ article_authors : "tiene"
    authors ||--o{ article_authors : "firma"
    articles ||--o{ article_tags : "etiqueta"
    tags ||--o{ article_tags : "agrupa"
    articles ||--o{ article_source_urls : "descubierta_en"
    articles ||--o{ fact_checks : "verifica"

    media_sources {
        smallint media_id PK
        varchar slug UK
        varchar display_name
        varchar base_domain
        varchar default_language
        boolean is_active
        timestamptz created_at
    }

    topics {
        smallint topic_id PK
        varchar slug UK
        varchar display_name
    }

    articles {
        varchar article_id PK
        smallint media_id FK
        smallint topic_id FK
        varchar section
        text title
        text title_norm
        text description
        text url UK
        varchar language
        text image_url
        varchar source_origin
        text source_path
        text body
        timestamptz published_at_utc
        timestamptz modified_at_utc
        timestamptz scraped_at_utc
        timestamptz cleaned_at_utc
        date published_date
        smallint published_year
        smallint published_month
        integer word_count
        integer char_count
        integer paragraph_count
        smallint author_count
        smallint tag_count
        boolean has_author
        boolean has_tags
        tsvector search_vector
        timestamptz ingested_at
        timestamptz updated_at
    }

    authors {
        integer author_id PK
        varchar name
        varchar name_norm UK
    }

    article_authors {
        varchar article_id PK_FK
        integer author_id PK_FK
        smallint author_order
    }

    tags {
        integer tag_id PK
        varchar name
        varchar slug UK
    }

    article_tags {
        varchar article_id PK_FK
        integer tag_id PK_FK
    }

    article_source_urls {
        varchar article_id PK_FK
        text global_url PK
    }

    fact_checks {
        bigint fact_check_id PK
        varchar article_id FK
        text claim_text
        varchar verdict
        numeric confidence
        varchar source_api
        text explanation
        jsonb evidence_urls
        timestamptz checked_at
    }

    pipeline_runs {
        bigint run_id PK
        timestamptz ran_at_utc
        text source_parquet
        integer input_rows
        integer filtered_rows
        integer deduplicated_rows
        integer output_rows
        integer upserted_rows
        integer duration_ms
        jsonb summary_json
        timestamptz created_at
    }
```

## 3. Tablas, claves, tipos de datos y relaciones

1. **`media_sources`** (`media_id` `SMALLINT GENERATED ALWAYS AS IDENTITY PK`, `slug` `VARCHAR(64) UNIQUE`): catálogo de periódicos (`1:N` hacia `articles`).
2. **`topics`** (`topic_id` `SMALLINT GENERATED ALWAYS AS IDENTITY PK`, `slug` `VARCHAR(64) UNIQUE`): taxonomía normalizada (`1:N` hacia `articles`).
3. **`articles`** (`article_id` `VARCHAR(64) PK`, `url` `TEXT UNIQUE`, `UNIQUE (media_id, title_norm)`):
   - Mantiene las mismas invariantes de unicidad aplicadas en Polars (`article_id`, `url` canónica y par `(media_id, title_norm)`).
   - Fechas UTC en `TIMESTAMPTZ` y métricas derivadas (`word_count`, `char_count`, `paragraph_count`, `published_date`, `published_year`, `published_month`) tipadas con `CHECK` de rango y no negatividad.
   - Columna generada almacenada `search_vector` (`TSVECTOR GENERATED ALWAYS AS ... STORED`) con pesos `A` (`title`), `B` (`description`) y `C` (`body`) usando diccionario `spanish`.
4. **`authors` y `article_authors`**: relación `N:M` con clave primaria compuesta `(article_id, author_id)` y columna `author_order` (`SMALLINT`).
5. **`tags` y `article_tags`**: relación `N:M` con clave primaria compuesta `(article_id, tag_id)`.
6. **`article_source_urls`**: relación `1:N` con clave primaria compuesta `(article_id, global_url)` para trazabilidad de portadas/secciones de origen.
7. **`fact_checks`**: relación `1:N` desde `articles` (`ON DELETE SET NULL`) con veredictos restringidos por `CHECK`, nivel de confianza `NUMERIC(4,3)` y URLs de evidencia en `JSONB`.
8. **`pipeline_runs`**: registro de auditoría por ejecución del pipeline con conteos de Polars, filas persistidas, duración y resumen completo en `JSONB`.

## 4. Índices diseñados

| Índice | Tabla | Tipo | Propósito |
| --- | --- | --- | --- |
| `idx_articles_media_published` | `articles` | B-tree compuesto | Noticias recientes por medio (`media_id`, `published_at_utc DESC NULLS LAST`). |
| `idx_articles_topic_published` | `articles` | B-tree compuesto | Filtrado cronológico por temática (`topic_id`, `published_at_utc DESC NULLS LAST`). |
| `idx_articles_published_date` | `articles` | B-tree parcial (`WHERE published_date IS NOT NULL`) | Informe diario y consultas por fecha de publicación. |
| `idx_articles_origin_published` | `articles` | B-tree compuesto | Segmentación `scraped` vs `seed_data`. |
| `idx_articles_search_vector` | `articles` | `GIN` | Búsqueda léxica en español para resolución de preguntas del agente. |
| `idx_articles_title_trgm` | `articles` | `GIN (gin_trgm_ops)` | Búsqueda difusa por similitud de titular con `pg_trgm`. |
| `idx_article_authors_author` | `article_authors` | B-tree compuesto | Navegación inversa autor -> artículos. |
| `idx_article_tags_tag` | `article_tags` | B-tree compuesto | Navegación inversa etiqueta -> artículos. |
| `idx_fact_checks_article` | `fact_checks` | B-tree compuesto | Historial de verificaciones por noticia. |
| `idx_fact_checks_verdict` | `fact_checks` | B-tree compuesto | Agregaciones por veredicto de fact-checking. |
| `idx_pipeline_runs_ran_at` | `pipeline_runs` | B-tree | Consulta de últimas ejecuciones del pipeline. |

## 5. Carga desde Polars e integración en Prefect

- [`storage/postgres/db.py`](../../storage/postgres/db.py): carga transaccional e idempotente (`sync_polars_dataframe`, `sync_parquet_to_postgres`) usando tablas temporales + `COPY` + `INSERT ... ON CONFLICT DO UPDATE`.
- [`pipeline/flows/ingest_and_clean_flow.py`](../../pipeline/flows/ingest_and_clean_flow.py): añade la tarea `persist-articles-postgres` tras `transform-articles-polars` (desactivable con `--skip-postgres`).

## 6. Consultas y verificación de rendimiento

Las consultas están implementadas en [`storage/postgres/queries.py`](../../storage/postgres/queries.py) y documentadas en [`storage/postgres/queries/sample_queries.sql`](../../storage/postgres/queries/sample_queries.sql).

Resultados observados tras cargar los **1.182 artículos** de `ingest/files/processed/articles.parquet` (con `264` autores y `2.196` etiquetas nuevas del lote, `1.319` vínculos artículo-autor, `4.828` vínculos artículo-etiqueta y `1.539` URLs globales):

- `latest_by_media_btree`: `0.171 ms` usando `Bitmap Index Scan (idx_articles_media_published)`.
- `daily_report_partial_date_idx`: `0.241 ms` usando `Index Only Scan (idx_articles_published_date)` + `Bitmap Index Scan (idx_articles_published_date)`.
- `top_tags_inverted_idx`: `2.619 ms`.
- `fulltext_search_gin` (forzando índice con `SET enable_seqscan = off` sobre el corpus de 1.182 filas): `9.782 ms` usando `Bitmap Index Scan on idx_articles_search_vector`.
- `trigram_title_similarity` (forzando índice con `SET enable_seqscan = off`): `7.110 ms` usando `Bitmap Index Scan on idx_articles_title_trgm`.

### <mark>6.1 Pruebas de rendimiento de escritura e impacto de índices</mark>

<mark>Resultados medidos con [`benchmarks/bench_postgres_write.py`](../../benchmarks/bench_postgres_write.py) (3 repeticiones por volumen sobre esquema aislado `bench_egia_write` con índices B-tree y GIN español, 16/12/2026; evidencia en [`bench_postgres_write.csv`](../../benchmarks/results/20261216T165709Z/bench_postgres_write.csv)):</mark>

| Estrategia | Filas | Mediana | Filas/s | MB/s | Tamaño total |
| --- | ---: | ---: | ---: | ---: | ---: |
| <mark>`row_by_row` (índices activos)</mark> | <mark>1.000</mark> | <mark>`0.2141 s`</mark> | <mark>4.671,2</mark> | <mark>2,096</mark> | <mark>1,33 MiB</mark> |
| <mark>`batch_on_conflict` (500/lote)</mark> | <mark>10.000</mark> | <mark>`0.9691 s`</mark> | <mark>10.318,4</mark> | <mark>4,680</mark> | <mark>13,09 MiB</mark> |
| <mark>`copy` (índices activos)</mark> | <mark>10.000</mark> | <mark>`0.4515 s`</mark> | <mark>22.149,2</mark> | <mark>10,046</mark> | <mark>13,09 MiB</mark> |
| <mark>`copy_then_indexes`</mark> | <mark>10.000</mark> | <mark>`0.3824 s`</mark> | <mark>26.152,5</mark> | <mark>11,862</mark> | <mark>8,95 MiB</mark> |
| <mark>`batch_on_conflict` (500/lote)</mark> | <mark>100.000</mark> | <mark>`9.4819 s`</mark> | <mark>10.546,5</mark> | <mark>4,834</mark> | <mark>90,85 MiB</mark> |
| <mark>`batch_values` (500/lote)</mark> | <mark>100.000</mark> | <mark>`7.8294 s`</mark> | <mark>12.772,4</mark> | <mark>5,854</mark> | <mark>90,85 MiB</mark> |
| <mark>`executemany`</mark> | <mark>100.000</mark> | <mark>`6.0949 s`</mark> | <mark>16.407,2</mark> | <mark>7,520</mark> | <mark>90,85 MiB</mark> |
| <mark>`copy` (índices activos)</mark> | <mark>100.000</mark> | <mark>`4.7134 s`</mark> | <mark>21.216,2</mark> | <mark>9,724</mark> | <mark>91,12 MiB</mark> |
| <mark>`copy_then_indexes`</mark> | <mark>100.000</mark> | <mark>`4.0389 s`</mark> | <mark>24.759,2</mark> | <mark>11,348</mark> | <mark>86,79 MiB</mark> |

<mark>En lectura posterior sobre 100.000 filas (`EXPLAIN (ANALYZE, BUFFERS)`): `spanish_full_text_search` `0.230 ms`, `daily_report_by_date` `1.233 ms` y `recent_by_media` `5.925 ms`. Conclusión operativa: `copy_then_indexes` es la opción óptima para cargas masivas iniciales y `COPY` a tabla temporal + `INSERT ... ON CONFLICT DO UPDATE` ([`storage/postgres/db.py`](../../storage/postgres/db.py)) combina alto rendimiento e idempotencia en el flujo diario.</mark>

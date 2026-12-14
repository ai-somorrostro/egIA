# Queries a Elasticsearch (`egia-articles-chunks`)

Catálogo de consultas documentadas y ejecutables para que el equipo de desarrollo explore, audite y consuma el índice `egia-articles-chunks` en el clúster **Elasticsearch 9.5.5** de `egIA`.

---

## 1. Acceso al índice y autenticación por API Key

Todas las consultas se autentican mediante **`ES_API_KEY`** (sin usuario ni contraseña) a través de [`ElasticConfig.from_env()`](../sync.py) y [`build_es_client()`](../sync.py), que configuran TLS y *failover* automático sobre los 3 nodos (`ES_NODE_1_HOST`, `ES_NODE_2_HOST`, `ES_NODE_3_HOST`).

Variables necesarias en `.env` (nunca publicar valores reales en Git):

```bash
ES_NODE_1_HOST=<ip-nodo-1>
ES_NODE_2_HOST=<ip-nodo-2>
ES_NODE_3_HOST=<ip-nodo-3>
ES_HTTP_PORT=9200
ES_SCHEME=https
ES_VERIFY_TLS=false   # o true + ES_CA_CERT_PATH / ES_SSL_ASSERT_FINGERPRINT
ES_API_KEY=<encoded_api_key_lectura>
ES_USERNAME=
ES_PASSWORD=
ES_INDEX_ARTICLES=egia-articles-chunks
```

Comprobación rápida de conectividad y permisos mínimos (`monitor`, `read`, `view_index_metadata`):

```bash
docker compose exec api python -m storage.elastic.sync --check
```

---

## 2. Catálogo de consultas disponibles

Todas las consultas usan exclusivamente campos definidos en [`articles_chunks.mapping.json`](../mappings/articles_chunks.mapping.json) (`article_id`, `chunk_id`, `media`, `topic`, `title`, `url`, `published_at`, `chunk_text`, `word_count`, `embedding`).

| ID | Pregunta que responde | Técnicas Elasticsearch |
| :--- | :--- | :--- |
| `Q1_bool_completa` | ¿Qué noticias recientes de El País, elDiario.es, RTVE o 20minutos tratan sobre vivienda (priorizando alquiler o desalojo en el titular), excluyendo opinión? | `bool` (`must`, `should`, `filter`, `must_not`), `boost`, `_source` |
| `Q2_fuzzy_highlight` | ¿Qué noticias coinciden con términos escritos con erratas (p. ej. `'inflaccion'`) mostrando los fragmentos exactos resaltados? | `multi_match`, `fuzziness: "AUTO"`, `prefix_length`, `highlight`, `_source` |
| `Q3_phrase_slop` | ¿Qué medios publican menciones próximas a `'salario mínimo interprofesional'` aunque existan palabras intercaladas? | `match_phrase`, `slop: 3`, `highlight`, `_source` |
| `Q4_aggs_media_topic` | ¿Cuántos artículos únicos y fragmentos aporta cada medio por temática, y cuál es la longitud media de sus fragmentos? | `size: 0`, `terms` anidado (`media` → `topic`), `cardinality(article_id)`, `avg`, `stats` |
| `Q5_aggs_daily_media` | ¿Cómo ha evolucionado el volumen diario de noticias únicas publicadas por cada medio en los últimos 14 días? | `bool.filter` (`range`), `date_histogram` diario, `terms(media)`, `cardinality(article_id)` |
| `Q6_text_paginated_optimized` | ¿Cómo paginar de forma estable noticias sobre `'inteligencia artificial'` ordenando por fecha sin transferir los vectores de 1024 dimensiones? | `multi_match`, `_source.includes/excludes`, `sort` determinista, `from`/`size`, `search_after` |

---

## 3. Cómo ejecutar las consultas

### A. Desde Python CLI (recomendado dentro del contenedor `api` o en local)

Listar las consultas y preguntas:

```bash
docker compose exec api python -m storage.elastic.queries.runner --list
```

Ejecutar todas las consultas y guardar el informe interpretado en Markdown:

```bash
docker compose exec api python -m storage.elastic.queries.runner \
  --all \
  --save-report storage/elastic/queries/resultados_reales.md
```

Ejecutar una sola consulta en formato JSON:

```bash
docker compose exec api python -m storage.elastic.queries.runner --query Q4_aggs_media_topic --json
```

### B. Desde Kibana Dev Tools

Exportar el cuerpo JSON listo para copiar y pegar en **Kibana → Management → Dev Tools**:

```bash
docker compose exec api python -m storage.elastic.queries.runner --export-devtools --query Q1_bool_completa
```

### C. Desde `curl` con API Key

```bash
# Exporta previamente el JSON de la consulta deseada:
docker compose exec api python -m storage.elastic.queries.runner --export-devtools --query Q4_aggs_media_topic

# Lanza la petición contra cualquiera de los 3 nodos usando ES_API_KEY:
curl -k -s -X GET "https://${ES_NODE_1_HOST}:9200/egia-articles-chunks/_search?pretty" \
  -H "Authorization: ApiKey ${ES_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{ "size": 0, "aggs": { "by_media": { "terms": { "field": "media", "size": 20 } } } }'
```

---

## 4. Cómo interpretar los resultados y optimizaciones

- **`filter` frente a `must` (`Q1_bool_completa`, `Q5_aggs_daily_media`):** las cláusulas `terms` sobre `media` y `range` sobre `published_at` van dentro de `bool.filter` porque no requieren puntuación de relevancia (`_score`) y Elasticsearch las cachea en *bitsets*, reduciendo latencia frente a ponerlas en `must`.
- **Exclusión del vector en `_source` (`Q1`, `Q2`, `Q3`, `Q6`):** cada documento contiene un `dense_vector` de **1024 dimensiones**. Excluir `embedding` en `_source` evita serializar y transferir kilobytes innecesarios en consultas de texto o metadatos.
- **`doc_count` frente a `cardinality(article_id)` (`Q4`, `Q5`):** como cada noticia está dividida en varios fragmentos (*chunks*), `doc_count` cuenta fragmentos mientras que `cardinality` sobre `article_id` devuelve el número real de **noticias únicas**.
- **Paginación con `search_after` (`Q6`):** para recorrer páginas profundas sin el límite de `from + size`, cada respuesta incluye `next_search_after` (par `[published_at, chunk_id]`) garantizando orden determinista sin duplicados ni huecos.
- **Métricas de rendimiento:** el runner extrae automáticamente `took` (latencia interna en ms dentro del clúster), `total_hits`, muestras con `highlight` cuando aplica y los principales *buckets* de cada agregación.

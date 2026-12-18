# API y portal

FastAPI sirve el portal en `/` y la API bajo `/api/v1`. Con la configuración
predeterminada, la URL local es `http://127.0.0.1:8080`; adapta host y puerto
al despliegue. La especificación interactiva está en `/docs`, ReDoc en
`/redoc` y OpenAPI en `/openapi.json`. Los ejemplos requieren el servicio
arrancado y sus dependencias; sus resultados dependen del corpus.

## Salud

```bash
curl -fsS http://127.0.0.1:8080/api/v1/health
```

`GET /health` y `GET /api/v1/health` devuelven el mismo contrato: `status`,
`service`, `version` y `dependencies`. El estado global solo depende de
Elasticsearch y embeddings. Examina también `llm_synthesis`, `postgres` y
`google_fact_check`; este último solo comprueba si hay clave configurada. La
respuesta HTTP satisfactoria no demuestra que haya noticias o que la
verificación externa funcione.

## Consulta RAG

```bash
curl -fsS http://127.0.0.1:8080/api/v1/query \
  -H 'Content-Type: application/json' \
  -d '{
    "question": "¿Qué noticias hay sobre vivienda?",
    "top_articles": 5,
    "include_fact_check": false
  }'
```

`POST /api/v1/query` acepta:

| Campo | Descripción |
| --- | --- |
| `question` | Obligatorio, entre 3 y 1000 caracteres. |
| `media` | Lista opcional de slugs, por ejemplo `["rtve", "elpais"]`. |
| `topic` | Slug opcional de temática. |
| `date_from`, `date_to` | Fechas opcionales en formato `YYYY-MM-DD`. |
| `top_articles` | Máximo de artículos, entre 1 y 200; si se omite, usa la configuración del servidor. |
| `similarity_threshold` | Umbral coseno entre -1 y 1; por defecto 0,40. |
| `include_fact_check` | Por defecto `true`; `false` omite la consulta a Google. |
| <mark>`include_trace`</mark> | <mark>Por defecto `false`; `true` incluye en `retrieval_trace` la vista previa del *prompt* enviado al LLM.</mark> |

Entre los campos de respuesta:

- `found` indica si se recuperaron artículos. `sources` contiene los artículos,
  sus URL, fragmentos y puntuaciones; `media_outlets` resume los medios.
- <mark>`abstained` y `abstention_reason` indican si el asistente se abstuvo explícitamente por falta de evidencia suficiente (`synthesis_mode: "abstained"` o `"no_results"`).</mark>
- <mark>`ai_notice` devuelve el aviso obligatorio de interacción con IA.</mark>
- `consensus_summary` es la síntesis, y `answer` añade las secciones de
  verificación y fuentes cuando corresponden. `synthesis_mode` puede ser
  `llm`, `extractive_fallback`, `no_results` <mark>o `abstained`</mark>.
- <mark>`explainability` incluye `groundedness_score`, `citation_coverage_ratio`, `lexical_overlap_ratio`, `claim_supports` y `limitations`.</mark>
- <mark>`retrieval_trace` expone la consulta, *stems* extraídos, índice, filtros aplicados, conteos de hits y fragmentos seleccionados.</mark>
- `similarity_threshold_used` es coseno; `similarity_threshold_pct` lo
  transforma como `(1 + coseno) / 2 * 100`. Similitud no significa veracidad.
- `fact_check.status` puede ser `checked`, `no_claims_found`,
  `not_configured`, `skipped` o `error`. Las valoraciones y porcentajes son
  estimaciones basadas en las fuentes disponibles, no una garantía de verdad.
  Examina los enlaces y las limitaciones antes de sacar conclusiones.
- `timings_ms` recoge tiempos de las etapas ejecutadas.

Una búsqueda sin resultados devuelve `found: false` y `synthesis_mode:
no_results`; no lanza una descarga de noticias. Para usar Google, omite
`include_fact_check` o establece `true` y configura la clave en el servidor.
Los datos de la petición se envían en segundo plano al destino Logstash
configurado <mark>con redacción automática de PII y hash seudonimizado con sal (retención de 30 días y purga mediante `python -m api.services.privacy_security --purge`)</mark>; consulta [privacidad](despliegue.md#6-problemas-frecuentes-y-privacidad).

## <mark>Privacidad y transparencia IA</mark>

```bash
curl -fsS http://127.0.0.1:8080/api/v1/privacy
```

<mark>`GET /api/v1/privacy` devuelve el aviso de IA (`ai_notice`), los datos recogidos, la finalidad, el plazo de conservación (`QUERY_LOG_RETENTION_DAYS`, 30 días por defecto), el mecanismo de purga y el responsable del tratamiento.</mark>

## Noticias en PostgreSQL

```bash
curl -fsS 'http://127.0.0.1:8080/api/v1/news/daily?limit=10'
curl -fsS 'http://127.0.0.1:8080/api/v1/news/media'
curl -fsS --get 'http://127.0.0.1:8080/api/v1/news/search' --data-urlencode 'q=vivienda'
```

| Ruta | Uso |
| --- | --- |
| `GET /api/v1/news/daily` | Listado diario. Admite `target_date` (`YYYY-MM-DD`), `media`, `topic` y `limit` (1–200). |
| `GET /api/v1/news/media` | Estadísticas por medio. |
| `GET /api/v1/news/search` | Búsqueda léxica: `q` obligatorio de 2–200 caracteres; admite `media`, `topic` y `limit` (1–50). |
| `GET /api/v1/news/articles/{article_id}` | Detalle de un artículo, incluidos autores, etiquetas y verificaciones guardadas. Usa un identificador obtenido de las otras rutas. |

Estas rutas requieren PostgreSQL; una respuesta vacía puede indicar que no
hay artículos para los filtros.

## Errores

- `422`: petición o parámetros que no cumplen el esquema.
- `503`: dependencia necesaria no disponible o PostgreSQL no configurado.
- `404`: el artículo solicitado no existe.
- `500`: error inesperado del servidor.

Comprueba el campo `detail`, el estado de las dependencias y los logs del
servicio. Algunos errores de fact-check aparecen en `fact_check.status` dentro
de una respuesta de consulta, no necesariamente como error HTTP.

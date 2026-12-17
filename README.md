# egIA

**Fact-checking asistido por IA.** Sistema completo de ingesta de noticias, búsqueda semántica vectorial en Elasticsearch, síntesis de consenso multi-medio con LLM local, contraste automático mediante la API de Google Fact Check y portal web accesible.

---

## Arquitectura general

1. **Ingesta automática (Prefect + Firecrawl + Kafka + Polars)**:
   - Recolecta noticias de **14 medios españoles** configurados (`20minutos`, `antena3`, `diario_publico`, `eitb`, `elcorreo`, `eldiario`, `elmundo`, `elpais`, `g24`, `lacuatro`, `larazon`, `okdiario`, `rtve`, `telecinco`) dos veces al día (**10:00** y **17:00** `Europe/Madrid`).
   - El flujo Prefect publica referencias a los Markdown capturados en `raw.articles` (productor idempotente con `url_hash` y esquema versionado), ejecuta el consumo acotado con commit manual **solo tras entrega confirmada** en `cleaned.articles` y Dead Letter Queue (`dlq.articles`), consume `cleaned.articles` antes de consolidar con Polars (incluyendo informe de calidad con umbrales), persiste metadatos y texto completo en **PostgreSQL** (`articles`, autores, etiquetas, fact-checks, `pipeline_runs`) e indexa chunks vectoriales (1024 dimensiones) en **Elasticsearch**. Firecrawl se usa solo en esta fase de ingesta, orquestada por Prefect; el LLM no puede invocarlo.
2. **Resolución de consultas (FastAPI + Nemotron 3.5 + Qwen3-8B + Google Fact Check)**:
   - Convierte la pregunta en lenguaje natural a un embedding con `nvidia/Nemotron-3.5-Embed-8B-BF16` (`vLLM`).
   - Busca por similitud coseno kNN en Elasticsearch (umbral por defecto del **70%** normalizado, `0.40` coseno, con guardia léxica y diversificación round-robin por medio) y enriquece autores y metadatos desde PostgreSQL.
   - Redacta el **consenso común entre los periódicos** con `Qwen/Qwen3-8B-GGUF` (`Q6_K`), con respaldo extractivo si el LLM no está disponible, abstención explícita cuando falta evidencia y neutralización de *prompt injection* sobre el contexto recuperado.
   - Invoca la herramienta de agente `google_fact_check_search` ([agent/tools/google_fact_check.py](agent/tools/google_fact_check.py) y [agent/loop.py](agent/loop.py)), calcula métricas de explicabilidad (respaldo por afirmación `[P*]`, cobertura de citas y traza completa de acceso a la base de conocimiento) y persiste el resultado en PostgreSQL.
   - Incluye aviso visible de interacción con IA, endpoint `GET /api/v1/privacy`, redacción automática de PII antes de enviar telemetría a Logstash, *rate limiting* y utilidad de purga por retención (`30 días`).
3. **Portal web accesible**:
   - Servido directamente desde FastAPI en `/` ([api/static/](api/static/)) con búsqueda en lenguaje natural, ajustes de similitud/volumen/traza, filtros por medio/temática/fechas, veredicto visual, panel desplegable de explicabilidad (`¿Por qué esta respuesta?`), bloque de Fact Check (`<details>`), aviso de IA + modal de privacidad, tarjetas de noticias consultadas y locución animada sincronizada con la escritura del consenso.

```mermaid
flowchart LR
    U["Usuario (Web /)"] --> API["FastAPI (:8080)<br/>PII Redact + Rate Limit"]
    API --> EMB["vLLM Embeddings<br/>Nemotron 3.5"]
    EMB --> ES["Elasticsearch<br/>kNN + guardia léxica + diversificación"]
    API --> PG["PostgreSQL<br/>Autores, metadatos y rol egia_reader"]
    ES --> LLM["vLLM LLM<br/>Qwen3-8B Q6_K"]
    LLM --> CONS["Consenso / Abstención + Explicabilidad"]
    CONS --> TOOL["Tool LLM<br/>Google Fact Check"]
    TOOL --> RANK["Filtro semántico +<br/>Ranking de periódicos"]
    RANK --> PG
    RANK --> U
```

---

## Modelos seleccionados

| Función | Modelo | Servicio / notas |
| --- | --- | --- |
| Embeddings | `nvidia/Nemotron-3.5-Embed-8B-BF16` | Servicio `vllm` (`8000`), vectores normalizados a 1024d |
| Redacción y contraste | `Qwen/Qwen3-8B-GGUF` (`Qwen3-8B-Q6_K.gguf`) | Servicio `vllm-llm` (`8001` en host / `8000` interno), `enable_thinking: false` |

La justificación y límites de esta selección se detallan en [docs/models/modelos-seleccionados.md](docs/models/modelos-seleccionados.md) y los informes de [docs/benchmarks/](docs/benchmarks/).

---

## Estructura del repositorio

```text
egIA/
├── agent/              # Bucle de agente y tool OpenAI-compatible para Google Fact Check
├── api/                # API FastAPI, configuración, servicios RAG/síntesis y frontend estático
│   ├── routers/        # Endpoints /health, /api/v1/query y /api/v1/news/*
│   ├── services/       # retrieval.py, synthesis.py, fact_check.py, pipeline.py
│   └── static/         # Interfaz web HTML/CSS/JS
├── docker/             # Dockerfiles de api, llm, pipeline, ingest, postgres, agent y evaluation
├── docs/               # Diseño (ES/PG), selección de modelos, benchmarks e informe
├── evaluation/         # Dataset y benchmarks reproducibles de embeddings y síntesis
├── img/                # Recursos gráficos del reportero animado servidos en /img
├── ingest/             # Fuentes, scraper y configuración de Firecrawl
├── openspec/           # Especificaciones y propuestas OpenSpec
├── pipeline/           # Productor/consumidor Kafka, limpieza Markdown, Polars y flujo Prefect
├── rag/                # Chunking y cliente HTTP vLLM de embeddings
├── storage/            # Sincronización Elasticsearch y esquema/consultas PostgreSQL
├── tests/              # Suite de tests unitarios (API, pipeline, scraper, ES, PG, evaluación)
├── docker-compose.yml        # Stack unificado (include de gpu, ingest y api)
├── docker-compose.gpu.yml    # Solo inferencia GPU (vllm embeddings + vllm-llm)
├── docker-compose.ingest.yml # Ingesta, Firecrawl, Kafka, Prefect y sincronización
├── docker-compose.api.yml    # Portal web y API REST FastAPI (desacoplado)
├── .env.example        # Plantilla de variables de entorno
└── requirements.txt    # Dependencias Python
```

---

## Puesta en marcha con Docker Compose

### 1. Configurar el entorno

```bash
cp .env.example .env
```

Edita `.env` con las credenciales y hosts necesarios de tu entorno (PostgreSQL de Firecrawl, `EGIA_POSTGRES_*`, nodos `ES_NODE_*` de Elasticsearch, `HF_TOKEN` si procede y `GOOGLE_FACT_CHECK_API_KEY`). Nunca subas ni compartas `.env`.

### 2. Arrancar los servicios

- **Despliegue desacoplado (producción actual)**:

```bash
# En el nodo GPU (solo vllm + vllm-llm)
docker compose -p egia-gpu -f docker-compose.gpu.yml up -d

# En el nodo de ingesta
docker compose -p egia-ingest -f docker-compose.ingest.yml up -d

# En el nodo API / kibana (192.168.136.210)
docker compose -p egia-api -f docker-compose.api.yml up -d --build
```

- **Todo en un único host (desarrollo local)**:

```bash
docker compose up -d
```

### 3. Servicios y puertos publicados

| Servicio | Puerto en host | Enlace por defecto | Descripción |
| --- | --- | --- | --- |
| `api` | `${API_PORT:-8080}` | `${API_BIND_HOST:-0.0.0.0}` | Portal web (`/`) y API REST (`/api/v1/*`) en `http://192.168.136.210:8080/` |
| `vllm` | `${VLLM_PORT:-8000}` | `${GPU_BIND_HOST:-0.0.0.0}` | Servidor de embeddings Nemotron 3.5 |
| `vllm-llm` | `${LLM_PORT:-8001}` | `${GPU_BIND_HOST:-0.0.0.0}` | Servidor de redacción Qwen3-8B Q6_K |
| `firecrawl-api` | `${FIRECRAWL_PORT:-3002}` | `${BIND_HOST:-127.0.0.1}` | API local de scraping |
| `prefect-server` | `${PREFECT_PORT:-4200}` | `${BIND_HOST:-127.0.0.1}` | Orquestador Prefect UI/API |
| `kafka` | `${KAFKA_PORT:-9092}` | `${BIND_HOST:-127.0.0.1}` | Broker Kafka (KRaft) |

> **Acceso desde otros equipos en red/VPN:** el portal web y la API están publicados en **`http://192.168.136.210:8080/`** (nodo `kibana`, documentación OpenAPI en `/docs`). Asegúrate de permitir el puerto TCP `8080` en el firewall del host de la API. Los puertos `8000` y `8001` del nodo GPU deben quedar restringidos por firewall/red privada a los nodos de `api` e `ingest`.

### 4. Comprobar estado

```bash
docker compose -p egia-api -f docker-compose.api.yml ps
curl -s http://192.168.136.210:8080/api/v1/health
```

---

## Endpoints principales de la API

- `GET /` — Portal web interactivo.
- `GET /health` y `GET /api/v1/health` — Estado de `elasticsearch`, `embeddings_vllm`, `llm_synthesis`, `postgres` y `google_fact_check`.
- `POST /api/v1/query` — Ejecuta el flujo completo (embedding -> kNN Elasticsearch -> consenso LLM -> Google Fact Check + ranking de medios).
- `GET /api/v1/news/daily` — Listado de noticias del día desde PostgreSQL.
- `GET /api/v1/news/media` — Catálogo y estadísticas por periódico/medio.
- `GET /api/v1/news/search?q=...` — Búsqueda léxica *full-text* en español sobre PostgreSQL.
- `GET /api/v1/news/articles/{article_id}` — Detalle completo de un artículo con autores, etiquetas y fact-checks guardados.

---

## Pipeline de ingesta y sincronización

- **Despliegue automático**: `pipeline-scheduler` registra en Prefect el flujo `egia-daily-10-17-madrid`, programado a las **10:00** y **17:00** (`Europe/Madrid`).
- **Flujo principal Prefect**: captura Markdown con Firecrawl, publica eventos en `raw.articles`, ejecuta el consumidor acotado hacia `cleaned.articles` (con DLQ `dlq.articles` y commit manual tras entrega confirmada), verifica `cleaned.articles`, procesa y valida calidad con Polars (`quality.py`) y sincroniza el Parquet resultante con PostgreSQL y Elasticsearch (la limpieza directa queda solo como respaldo explícito cuando `use_kafka=False`).
- **Kafka en el flujo**: `article_cleaner_consumer` (`raw.articles` -> `cleaned.articles` / `dlq.articles`) y `cleaned_article_consumer` (`cleaned.articles`) se ejecutan de forma acotada y secuencial dentro del flow Prefect (`wait_for`), usando productor idempotente (`acks=all`, `enable.idempotence=True`) y esquemas versionados (`1.0`). Kafka es un broker KRaft de un solo nodo en Compose, no un clúster de alta disponibilidad.
- **PostgreSQL (`egia-postgres`)**: inicializado desde [`storage/postgres/init/01_schema.sql`](storage/postgres/init/01_schema.sql) y [`storage/postgres/init/02_seed_catalogs.sql`](storage/postgres/init/02_seed_catalogs.sql) mediante [`docker/postgres/docker-compose.yml`](docker/postgres/docker-compose.yml).
- **Ejecución manual inmediata del flujo de ingesta**:

```bash
docker compose exec pipeline-scheduler python -m pipeline.flows.ingest_and_clean_flow --run-now --limit-per-media 2
```

- **Comprobación o sincronización manual hacia Elasticsearch**:

```bash
python -m storage.elastic.sync --check
python -m storage.elastic.sync
```

La sincronización necesita el Parquet generado por el pipeline, el servicio
de embeddings y acceso a Elasticsearch. Consulta las
[condiciones y permisos](docs/despliegue.md#4-primera-ingesta-y-datos).
Para inspeccionar Kafka, sus topics y el consumer group, consulta la
[guía de despliegue](docs/despliegue.md#kafka-y-consumer).

---

## Tests, benchmarks y validación reproducible

El `Makefile` centraliza los comandos principales:

```bash
make test        # Suite completa de tests unitarios
make quality     # Validación de calidad en Polars (dry-run)
make bench-pg    # Benchmark de escritura e índices en PostgreSQL
make eval-e2e    # Evaluación integral E2E (BLEU, ROUGE, Tríada RAG, abstención)
make eval-bias   # Pruebas de sesgo de género y representatividad de fuentes
make purge-logs  # Purga de logs de consultas anteriores al plazo de retención
make validate    # Validación E2E (añadir --offline sin servicios activos)
```

Para ejecutar la suite de tests unitarios manualmente:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

### Resolución de problemas frecuentes

- **GPU con 0 GB de VRAM en el panel de recursos:** verifica `docker ps -a` en el nodo GPU; si `egia-gpu-vllm-1` y `egia-gpu-vllm-llm-1` aparecen como `Exited (0)`, levántalos con `docker compose -p egia-gpu -f docker-compose.gpu.yml up -d`.
- **Mensajes en `dlq.articles` o retraso en Kafka:** inspecciona el consumer group y el topic DLQ; los offsets solo se confirman tras entrega verificada en `cleaned.articles` o `dlq.articles`.
- **PostgreSQL sin permisos de escritura en la API:** el rol `egia_reader` es de solo lectura por diseño (`03_security_roles.sql`); usa el usuario propietario únicamente en ingesta y migraciones.

---

## Documentación adicional

- Documentación del envío de logs de vLLM a Logstash: [docs/logs_vllm_logstash.md](docs/logs_vllm_logstash.md)
- Bases funcionales originales: [docs/bases_del_proyecto.md](docs/bases_del_proyecto.md)
- Diseño de Elasticsearch: [docs/design/elasticsearch_cluster.md](docs/design/elasticsearch_cluster.md)
- Esquema de PostgreSQL: [docs/design/postgresql_schema.md](docs/design/postgresql_schema.md)
- Selección de modelos: [docs/models/modelos-seleccionados.md](docs/models/modelos-seleccionados.md)
- Informes de benchmarks: [docs/benchmarks/](docs/benchmarks/)
- GPU monitoring: [docs/monitorizacion_gpu.md](docs/monitorizacion_gpu.md)

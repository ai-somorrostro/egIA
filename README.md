# egIA

**Fact-checking asistido por IA.** Sistema completo de ingesta de noticias, búsqueda semántica vectorial en Elasticsearch, síntesis de consenso multi-medio con LLM local, contraste automático mediante la API de Google Fact Check y portal web accesible.

---

## Arquitectura general

1. **Ingesta automática (Prefect + Firecrawl + Kafka + Polars)**:
   - Recolecta noticias de **14 medios españoles** configurados (`20minutos`, `antena3`, `diario_publico`, `eitb`, `elcorreo`, `eldiario`, `elmundo`, `elpais`, `g24`, `lacuatro`, `larazon`, `okdiario`, `rtve`, `telecinco`) dos veces al día (**10:00** y **17:00** `Europe/Madrid`).
   - El flujo Prefect publica referencias a los Markdown capturados en Kafka y, a continuación, limpia directamente los ficheros pendientes como reconciliación antes de Polars. El consumer Kafka también limpia eventos en paralelo, pero el flujo programado no espera sus resultados ni depende de `cleaned.articles` para continuar. Polars consolida el corpus; el flujo persiste metadatos y texto completo en **PostgreSQL** (`articles`, autores, etiquetas, fact-checks) e indexa chunks vectoriales (1024 dimensiones) en **Elasticsearch**. Firecrawl se usa solo en esta fase de ingesta, orquestada por Prefect; el LLM no puede invocarlo.
2. **Resolución de consultas (FastAPI + Nemotron 3.5 + Qwen3-8B + Google Fact Check)**:
   - Convierte la pregunta en lenguaje natural a un embedding con `nvidia/Nemotron-3.5-Embed-8B-BF16` (`vLLM`).
   - Busca por similitud coseno kNN en Elasticsearch (umbral por defecto del **70%** normalizado, `0.40` coseno, con filtro léxico para descartar falsos positivos fronterizos) y enriquece autores y metadatos desde PostgreSQL.
   - Redacta el **consenso común entre los periódicos** con `Qwen/Qwen3-8B-GGUF` (`Q6_K`), con respaldo extractivo si el LLM no está disponible.
   - Invoca la herramienta de agente `google_fact_check_search` ([agent/tools/google_fact_check.py](agent/tools/google_fact_check.py) y [agent/loop.py](agent/loop.py)), que es la **única herramienta invocable por el LLM**. El filtrado semántico de los *claims*, el cálculo del porcentaje de coincidencia del consenso, la extracción de resumen y enlaces, la **tabla porcentual de cercanía por medio** y la persistencia en PostgreSQL se implementan en [`api/services/fact_check.py`](api/services/fact_check.py).
3. **Portal web accesible**:
   - Servido directamente desde FastAPI en `/` ([api/static/](api/static/)) con búsqueda en lenguaje natural, ajustes de similitud/volumen, filtros por medio/temática/fechas, veredicto visual, bloque de Fact Check desplegable (`<details>`), tarjetas de noticias consultadas y locución animada sincronizada con la escritura del consenso.

```mermaid
flowchart LR
    U["Usuario (Web /)"] --> API["FastAPI (:8080)"]
    API --> EMB["vLLM Embeddings<br/>Nemotron 3.5"]
    EMB --> ES["Elasticsearch<br/>kNN + filtro léxico"]
    API --> PG["PostgreSQL<br/>Autores y metadatos"]
    ES --> LLM["vLLM LLM<br/>Qwen3-8B Q6_K"]
    LLM --> CONS["Consenso entre medios"]
    CONS --> TOOL["Tool LLM<br/>Google Fact Check"]
    TOOL --> RANK["Filtro semántico +<br/>Ranking de periódicos"]
    RANK --> PG
    RANK --> U
```

### Ecosistema ELK (monitorización y logs)

- **Elasticsearch**: clúster `egia` de tres nodos; guarda los chunks vectoriales (`egia-articles-chunks*`) y los índices de monitorización. HTTP en `9200`, transporte interno en `9300`, con seguridad X-Pack (TLS y autenticación).
- **Logstash**: recibe las métricas de Metricbeat por Beats (`5044`) y las preguntas del chatbot por HTTP (`5050`), y las indexa en `metricbeat-egia-*` y `egia-chatbot-logs-*`.
- **Kibana**: interfaz en `5601` para explorar índices, dashboards y Stack Monitoring.
- **Metricbeat (Beats)**: agente que recoge métricas del host (CPU, memoria, red, procesos). La configuración incluida apunta directamente a Elasticsearch; Logstash también admite entrada Beats si se configura como destino.

Las credenciales, rutas de certificados y huellas TLS no se versionan: se pasan por variables de entorno (`ES_PASSWORD`, `ES_SSL_ASSERT_FINGERPRINT`, `LOGSTASH_URL`) o se configuran únicamente en el host desplegado.
Elasticsearch, Kibana, Logstash y Metricbeat no se arrancan con el Compose de la raíz.

---

## Modelos seleccionados

| Función | Modelo | Servicio / notas |
| --- | --- | --- |
| Embeddings | `nvidia/Nemotron-3.5-Embed-8B-BF16` | Servicio `vllm` (`8000`), vectores normalizados a 1024d |
| Redacción y contraste | `Qwen/Qwen3-8B-GGUF` (`Qwen3-8B-Q6_K.gguf`) | Servicio `vllm-llm` (`8001` en host / `8000` interno), `enable_thinking: false`. Compose configura por defecto ese nombre tanto en el servidor como en la API; si se cambia, deben coincidir `LLM_MODEL` y `DOCKER_LLM_MODEL`. Fuera de Compose, el valor por defecto de la API es distinto. |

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
├── docker/             # Dockerfiles operativos: api, llm, pipeline y postgres (ingest, agent y evaluation son stubs vacíos)
├── docs/               # Diseño (ES/PG), selección de modelos, benchmarks e informe
├── evaluation/         # Dataset, herramientas y evidencia de benchmarks
├── img/                # Recursos gráficos del reportero animado servidos en /img
├── ingest/             # Fuentes, scraper y configuración de Firecrawl
├── openspec/           # Especificaciones y propuestas OpenSpec
├── pipeline/           # Productor/consumidor Kafka, limpieza Markdown, Polars y flujo Prefect
├── rag/                # Chunking y cliente HTTP vLLM de embeddings
├── storage/            # Sincronización Elasticsearch y esquema/consultas PostgreSQL
├── tests/              # Suite de tests unitarios (API, pipeline, scraper, ES, PG, evaluación)
├── docker-compose.yml  # Servicios principales; PostgreSQL egIA y ELK son externos
├── .env.example        # Plantilla de variables de entorno
└── requirements.txt    # Dependencias Python
```

---

## Puesta en marcha con Docker Compose

La [guía de despliegue y operación](docs/despliegue.md) describe requisitos,
configuración, arranque distribuido, comprobaciones y solución de problemas.
El Compose de la raíz **no** incluye PostgreSQL de egIA ni Elasticsearch:
deben estar disponibles y accesibles desde los contenedores. El PostgreSQL
`nuq-postgres` pertenece a Firecrawl y no lo sustituye.

Se necesita Docker con Compose y acceso al daemon, una GPU NVIDIA y un runtime
configurado para los dispositivos CDI solicitados por Compose, acceso a las
imágenes y modelos, y espacio para sus descargas y datos. La ejecución conjunta
de los dos modelos y la capacidad bajo carga deben verificarse en el hardware
de destino; las pruebas documentadas no establecen un mínimo de VRAM.

### 1. Configurar los servicios externos y el entorno

Prepara Elasticsearch y PostgreSQL de egIA siguiendo la
[guía](docs/despliegue.md#2-preparar-postgresql-y-elasticsearch). Si aún no
existe un archivo de configuración local, crea uno:

```bash
cp .env.example .env
```

No sobrescribas un `.env` existente. Configura los hosts, autenticación y TLS
de Elasticsearch, `POSTGRES_PASSWORD` para Firecrawl y `EGIA_POSTGRES_HOST` y
`EGIA_POSTGRES_PASSWORD` para la base de egIA. `HF_TOKEN` se usa si el acceso
al modelo lo requiere; `GOOGLE_FACT_CHECK_API_KEY` es necesaria para consultar
Google Fact Check. Nunca subas ni compartas `.env`.

### 2. Arrancar y poblar los servicios

```bash
docker compose up -d --build
```

El primer arranque puede requerir descargar imágenes y modelos. El scheduler
sincroniza los datos locales existentes y programa la ingesta a las 10:00 y
17:00, hora de Madrid. Un clon nuevo no incluye el corpus local de noticias;
consulta la [primera ingesta](docs/despliegue.md#4-primera-ingesta-y-datos)
para ejecutarla sin esperar al horario.

Para reconstruir únicamente la API y el portal web sin reiniciar los contenedores de modelos (`vllm` y `vllm-llm`):

```bash
docker compose up -d --build --no-deps api
```

### 3. Servicios y puertos publicados

| Servicio | Puerto en host | Enlace por defecto | Descripción |
| --- | --- | --- | --- |
| `api` | `${API_PORT:-8080}` | `${API_BIND_HOST:-0.0.0.0}` | Portal web (`/`) y API REST (`/api/v1/*`) |
| `vllm` | `${VLLM_PORT:-8000}` | `${BIND_HOST:-127.0.0.1}` | Servidor de embeddings Nemotron 3.5 |
| `vllm-llm` | `${LLM_PORT:-8001}` | `${BIND_HOST:-127.0.0.1}` | Servidor de redacción Qwen3-8B Q6_K |
| `firecrawl-api` | `${FIRECRAWL_PORT:-3002}` | `${BIND_HOST:-127.0.0.1}` | API local de scraping |
| `prefect-server` | `${PREFECT_PORT:-4200}` | `${BIND_HOST:-127.0.0.1}` | Orquestador Prefect UI/API |
| `kafka` | `${KAFKA_PORT:-9092}` | `${BIND_HOST:-127.0.0.1}` | Broker Kafka (KRaft) |

> **Acceso desde otros equipos en red/VPN:** el servicio `api` escucha en `0.0.0.0:8080` por defecto para que otros usuarios puedan acceder vía `http://<IP-del-servidor>:8080/` (asegúrate de permitir el puerto TCP `8080` en el firewall del host). El resto de servicios internos permanecen ligados a `127.0.0.1`.

### 4. Comprobar estado

```bash
docker compose ps
curl -fsS http://127.0.0.1:8080/api/v1/health
```

Revisa cada dependencia y la cantidad de artículos, no solo el estado global.
Accede al portal en `http://127.0.0.1:8080/` y a la documentación interactiva
en `http://127.0.0.1:8080/docs`. Las URLs utilizan el puerto por defecto;
adáptalas si se configura `API_PORT`. Véase la
[comprobación de extremo a extremo](docs/despliegue.md#5-comprobar-el-sistema).

---

## Endpoints principales de la API

- `GET /` — Portal web interactivo.
- `GET /health` y `GET /api/v1/health` — Informa de `elasticsearch`, `embeddings_vllm`, `llm_synthesis`, `postgres` y `google_fact_check`; el `status` global solo depende de `elasticsearch` y `embeddings_vllm`, y `google_fact_check` se marca `ok` si la clave API está configurada (sin consultar Google).
- `POST /api/v1/query` — Ejecuta el flujo completo (embedding -> kNN Elasticsearch -> consenso LLM -> Google Fact Check + ranking de medios).
- `GET /api/v1/news/daily` — Listado de noticias del día desde PostgreSQL.
- `GET /api/v1/news/media` — Catálogo y estadísticas por periódico/medio.
- `GET /api/v1/news/search?q=...` — Búsqueda léxica *full-text* en español sobre PostgreSQL.
- `GET /api/v1/news/articles/{article_id}` — Detalle completo de un artículo con autores, etiquetas y fact-checks guardados.

Ejemplo de consulta sin recurrir a Google Fact Check:

```bash
curl -fsS http://127.0.0.1:8080/api/v1/query \
  -H 'Content-Type: application/json' \
  -d '{"question":"¿Qué noticias hay sobre vivienda?","include_fact_check":false}'
```

La respuesta depende del corpus indexado. Consulta la [guía de la API](docs/api.md)
para filtros, estados, errores y ejemplos adicionales. OpenAPI también está
disponible en `/openapi.json` y ReDoc en `/redoc`.

---

## Pipeline de ingesta y sincronización

- **Despliegue automático**: `pipeline-scheduler` registra en Prefect el flujo `egia-daily-10-17-madrid`, programado a las **10:00** y **17:00** (`Europe/Madrid`).
- **Flujo principal Prefect**: captura Markdown con Firecrawl, publica eventos en `raw.articles`, limpia directamente los Markdown pendientes como reconciliación, procesa el corpus limpio con Polars y sincroniza el Parquet resultante con PostgreSQL y Elasticsearch.
- **Kafka paralelo**: `pipeline-consumer` escucha `raw.articles`, resuelve las rutas de Markdown compartidas, limpia los ficheros en `ingest/files/cleaned/` y emite eventos en `cleaned.articles`. Actualmente no hay un consumidor posterior de `cleaned.articles`; el scheduler no espera al consumer y continúa con la limpieza directa. Kafka es un broker KRaft de un solo nodo en Compose, no un clúster de alta disponibilidad.
- **PostgreSQL (`egia-postgres`)**: inicializado desde [`storage/postgres/init/01_schema.sql`](storage/postgres/init/01_schema.sql) y [`storage/postgres/init/02_seed_catalogs.sql`](storage/postgres/init/02_seed_catalogs.sql) mediante [`docker/postgres/docker-compose.yml`](docker/postgres/docker-compose.yml).
- **Ejecución manual inmediata del flujo de ingesta**:

```bash
docker compose exec pipeline-scheduler python -m pipeline.flows.ingest_and_clean_flow --run-now --limit-per-media 2
```

- **Comprobación o sincronización manual hacia Elasticsearch**:

```bash
docker compose exec pipeline-scheduler python -m storage.elastic.sync --check
docker compose exec pipeline-scheduler python -m storage.elastic.sync
```

La sincronización necesita el Parquet generado por el pipeline, el servicio
de embeddings y acceso a Elasticsearch. Consulta las
[condiciones y permisos](docs/despliegue.md#4-primera-ingesta-y-datos).
Para inspeccionar Kafka, sus topics y el consumer group, consulta la
[guía de despliegue](docs/despliegue.md#kafka-y-consumer).

---

## Tests

Con Python 3.12 y acceso a las dependencias, crea un entorno local e instala
los paquetes desde la raíz:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Después, para la API y el portal:

```bash
.venv/bin/python -m unittest tests/test_api.py -v
```

Para el resto de pruebas y las pruebas de evaluación:

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest discover -s tests/evaluation -v
```

Algunas pruebas de integración son opcionales y necesitan servicios o
configuración adicional. Consulta los detalles en la
[guía de operación](docs/despliegue.md#8-desarrollo-y-pruebas).

---

## Documentación adicional

Consulta el [índice de documentación](docs/README.md): despliegue y operación,
API, diseño del pipeline y almacenamiento, modelos, benchmarks, informe del
asistente y bases funcionales históricas.

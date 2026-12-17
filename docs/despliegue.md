# Despliegue y operación

Esta guía describe la configuración distribuida del repositorio. Salvo que se
indique lo contrario, los comandos se ejecutan desde la raíz del proyecto, en
la máquina donde corre el Compose principal. No sustituye la configuración de
red, credenciales y certificados del entorno de evaluación.

## 1. Requisitos

- Docker y Docker Compose con acceso al daemon. El Compose utiliza `env_file`
  con `required: false`, por lo que se necesita una versión compatible.
- GPU NVIDIA, controladores y runtime configurados para CDI: los servicios de
  modelos solicitan `nvidia.com/gpu=all`. Comprueba la disponibilidad de la GPU
  y del dispositivo CDI en el host antes de arrancar; no es suficiente que
  Docker esté instalado. Consulta la [guía de CDI de NVIDIA](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/cdi-support.html)
  para preparar y verificar la configuración compatible con tu host.
- Acceso de red a los registros de imágenes y a Hugging Face para descargar los
  modelos; espacio suficiente para imágenes, pesos, volúmenes y corpus.
  `HF_TOKEN` es opcional salvo que la descarga de tu entorno lo requiera.
- PostgreSQL de egIA y Elasticsearch accesibles desde los contenedores, con
  credenciales y TLS configurados. Kibana, Logstash y Metricbeat son servicios
  externos opcionales para la operación y monitorización.
- Para contrastar con Google, acceso a Internet y una clave válida de Google
  Fact Check Tools API. Sin ella, la consulta puede ejecutarse, pero el
  fact-check aparece como `not_configured`.

Los dos servicios vLLM comparten GPU y volumen de caché. Los ajustes de Compose
reservan fracciones de memoria, pero no garantizan que ambos quepan ni que
funcionen bajo carga en otro equipo. El
[benchmark del redactor](benchmarks/llm-qwen3-q6-20261209.md) no probó la
coexistencia con el servicio de embeddings. Verifica la capacidad en el host
real. Las imágenes con etiquetas `latest` pueden cambiar; registra versiones o
digests utilizados en la evaluación para poder repetirla.

## 2. Preparar PostgreSQL y Elasticsearch

El Compose de la raíz crea `nuq-postgres` para Firecrawl. La aplicación usa
otra base de datos, `egia-postgres`, y un clúster Elasticsearch externos al
Compose principal. Necesitas acceso desde la red de Docker a ambos.

Para una instalación nueva de PostgreSQL con los archivos del repositorio, en
el **host que ejecutará PostgreSQL**, con una copia del proyecto y configuración
local propia:

1. Si no existe `.env`, crea uno desde `.env.example` y define
   `EGIA_POSTGRES_PASSWORD` y, si corresponde, usuario, base y puerto. No
   sobrescribas una configuración existente ni compartas sus secretos.
2. Desde la raíz de esa copia, construye la imagen y arranca su Compose:

   ```bash
   docker build -f docker/postgres/Dockerfile -t egia-postgres:16 .
   docker compose --env-file .env -f docker/postgres/docker-compose.yml up -d
   docker compose --env-file .env -f docker/postgres/docker-compose.yml ps
   ```

La imagen incorpora los scripts de esquema y catálogos. El contenedor usa
`network_mode: host`: restringe el puerto mediante firewall y `pg_hba.conf`.
Los scripts de inicialización de la imagen PostgreSQL se ejecutan al crear un
directorio de datos vacío; reconstruir la imagen no reinicializa un volumen ya
existente. No borres el volumen para forzar la inicialización sin una copia de
seguridad y autorización.

La guía de [PostgreSQL](design/postgresql_schema.md) explica el esquema. Si se
usa una instancia existente en lugar de la imagen, verifica esquema, catálogos,
extensión `pg_trgm`, permisos y compatibilidad antes de utilizarla.

Elasticsearch no tiene un Compose de instalación en este repositorio. Prepara
un clúster accesible, con autenticación y certificado HTTP verificable; consulta
la [instalación oficial de Elasticsearch autogestionado](https://www.elastic.co/docs/deploy-manage/deploy/self-managed/installing-elasticsearch)
y la [topología de referencia del proyecto](design/elasticsearch_cluster.md).
La instalación y los certificados del clúster deben adaptarse al entorno: no
están automatizados por este repositorio. El indexador
intenta configurar ILM y plantilla, y crea el índice si no existe; necesita
permisos acordes, además de permisos de lectura, escritura y monitorización.
Los avisos de ILM o plantilla no deben ignorarse. No apliques plantillas de
nodos a un clúster existente sin revisar su configuración.

## 3. Configurar y arrancar la aplicación

En el host del Compose principal, crea `.env` desde `.env.example` solo si no
existe ya. Edita el archivo localmente:

| Variables | Uso |
| --- | --- |
| `POSTGRES_PASSWORD` | Contraseña obligatoria de la base interna de Firecrawl. Es independiente de PostgreSQL de egIA. |
| `EGIA_POSTGRES_HOST`, `EGIA_POSTGRES_PORT`, `EGIA_POSTGRES_DB`, `EGIA_POSTGRES_USER`, `EGIA_POSTGRES_PASSWORD` | Conexión a la base de egIA. El host debe ser alcanzable **desde los contenedores**; `localhost` dentro de un contenedor no identifica automáticamente al host ni a otro contenedor. |
| `ES_NODE_1_HOST`, `ES_NODE_2_HOST`, `ES_NODE_3_HOST`, `ES_HTTP_PORT`, `ES_SCHEME` | Direcciones del clúster. Se pueden configurar solo los nodos disponibles. |
| `ES_API_KEY` o `ES_USERNAME` y `ES_PASSWORD` | Autenticación Elasticsearch; si hay API key, el cliente la prioriza. |
| `ES_CA_CERT_PATH` o `ES_SSL_ASSERT_FINGERPRINT` | Verificación TLS. Si se usa un archivo CA, la ruta debe existir **dentro de cada contenedor cliente**; el Compose monta el proyecto en `/app`, pero no monta automáticamente certificados externos. |
| `EMBEDDING_MODEL`, `EMBEDDING_DIMS`, `EMBEDDING_MODEL_VERSION` | Configuración de embeddings e índice. Cambiar modelo, formato o dimensiones requiere comprobar compatibilidad y planificar reindexación. |
| `VLLM_BASE_URL`, `DOCKER_VLLM_BASE_URL` | En Compose, la primera URL la usa el scheduler y la segunda la API; ambas tienen por defecto la dirección interna de `vllm`. |
| `LLM_MODEL`, `DOCKER_LLM_MODEL`, `DOCKER_LLM_BASE_URL` | En Compose, el primer nombre lo publica el servidor; el segundo lo usa la API y debe coincidir. La URL de la API tiene un valor interno por defecto. Los pesos GGUF están fijados en el servidor. |
| `DOCKER_RAG_SIMILARITY_THRESHOLD` | Umbral coseno que Compose pasa a la API; prevalece sobre `RAG_SIMILARITY_THRESHOLD` del archivo de entorno de ese servicio. |
| `GOOGLE_FACT_CHECK_API_KEY` | Habilita las consultas a Google Fact Check. |
| `LOGSTASH_URL` | Destino de los datos de las preguntas; revisa privacidad y conectividad antes de exponer la API. |
| `LOGSTASH_BEATS_HOST`, `LOGSTASH_CA_CERT_PATH` | Destino Beats (puerto TLS 5045) y CA de Logstash para logs vLLM desde el host GPU. |
| `FILEBEAT_VERSION` | Versión de Filebeat; mantenla en la misma versión mayor que Elasticsearch. |

Conserva las contraseñas y claves fuera de Git. Limita la exposición de la API:
por defecto escucha en `0.0.0.0`; `API_BIND_HOST` y `API_PORT` permiten
ajustarla. Los demás puertos publicados usan `BIND_HOST`, cuyo valor por
defecto es `127.0.0.1`. El archivo Compose monta el directorio del proyecto en
los contenedores de API y pipeline; protege los archivos locales y sus permisos.

Arranca los servicios:

- **Todo en un único host** (usa `docker-compose.yml` con `include` de los tres planos):

```bash
docker compose up -d --build
docker compose ps
```

- **Despliegue desacoplado por nodo** (recomendado para dedicar la GPU solo a inferencia):

```bash
# En el nodo GPU (solo inferencia vLLM: embeddings + LLM redactor)
docker compose -p egia-gpu -f docker-compose.gpu.yml up -d --build

# En el nodo de ingesta (Firecrawl + Kafka + Prefect + pipeline)
# Si corre separado de gpu, configura GPU_HOST o INGEST_VLLM_BASE_URL en .env
docker compose -p egia-ingest -f docker-compose.ingest.yml up -d --build

# En el nodo API / web (p. ej. kibana; configura GPU_HOST=<IP_NODO_GPU> en .env)
docker compose -p egia-api -f docker-compose.api.yml up -d --build
```

### Enviar logs vLLM a Logstash

En el host GPU, Filebeat recoge stdout/stderr solo de los servicios `vllm` y
`vllm-llm`, y envía los eventos por Beats con validación TLS. Configura
`LOGSTASH_BEATS_HOST` con el nombre DNS incluido en el certificado de Logstash,
`LOGSTASH_CA_CERT_PATH` con la ruta local a la CA y permite en el firewall el
puerto TLS 5045 solo desde el host GPU. El
puerto Beats existente 5044 se conserva para no interrumpir clientes actuales;
no lo expongas a redes no confiables. En el host Logstash,
la unidad [`logstash.service`](../storage/elastic/systemd/logstash.service)
configura las rutas de los certificados TLS y la CA de Elasticsearch. El
secreto `ES_PASSWORD` se guarda en el keystore de Logstash, no en el pipeline.
El registro del pipeline está en
[`pipelines.yml`](../storage/elastic/logstash/pipelines.yml) y su configuración
en [`services-metrics.conf`](../storage/elastic/logstash/services-metrics.conf).
Adapta las rutas de instalación de la unidad si Logstash está instalado en
otro directorio. Consulta la [guía del despliegue realizado](./logs/logs_vllm_logstash.md)
para los pasos de instalación y verificación por host.

La configuración presupone que Docker guarda los logs bajo
`/var/lib/docker/containers`; adapta el montaje y las rutas de Filebeat si el
daemon utiliza otro `data-root`. Antes de activar el envío, comprueba que los
logs del servidor no incluyan prompts, credenciales u otros datos sensibles:
a diferencia del registro de consultas de la API, estos logs no se redactan.

Activa el agente con:

```bash
docker compose -p egia-gpu -f docker-compose.gpu.yml --profile log-shipping up -d --force-recreate vllm vllm-llm filebeat
docker compose -p egia-gpu -f docker-compose.gpu.yml --profile log-shipping logs --tail=100 filebeat
```

La recreación de los dos servicios vLLM puede interrumpir inferencia y volver
a cargar los modelos. El agente usa el socket de Docker para descubrir los
contenedores; aunque el montaje del socket es de solo lectura, la API del
daemon concede acceso amplio a Docker. Ejecuta este agente solo en un host de
confianza. El CA y los certificados del servidor Logstash deben existir en sus
respectivos hosts y no deben añadirse al repositorio.

### Enviar logs de Firecrawl a Logstash

El servicio `firecrawl-api` envía sus logs por syslog/TLS al receptor rsyslog
de `192.168.136.210`, que los guarda en `/var/log/egia/firecrawl.log`.
El pipeline independiente `firecrawl-logs` lee ese archivo con un `sincedb`
persistente y los envía al índice diario existente `egia-chatbot-logs-*`,
marcados con `source=egia-firecrawl`. Su configuración y registro están en
[`firecrawl-logs.conf`](../storage/elastic/logstash/firecrawl-logs.conf) y
[`pipelines.yml`](../storage/elastic/logstash/pipelines.yml). Consulta
[`logs_firecrawl_logstash.md`](./logs/logs_firecrawl_logstash.md) para desplegar y
verificar el pipeline sin modificar el pipeline `services-metrics`.

Las preguntas del API (`source=egia-api`) y los logs de vLLM
(`source=egia-vllm`) se escriben en el mismo índice diario
`egia-chatbot-logs-*`; el campo `source` permite distinguirlos en Kibana. El
agente conserva una cola local en el volumen `egia_filebeat-data` para tolerar
interrupciones breves de Logstash.

El primer arranque descarga imágenes y modelos. `vllm-llm` espera a que
`vllm` esté sano y la API espera a ambos. Revisa los logs si un servicio no
arranca:

```bash
docker compose logs --tail=100 vllm vllm-llm api pipeline-scheduler
```

No compartas logs sin revisar antes que no contengan datos sensibles.

## 4. Primera ingesta y datos

El scheduler se registra en Prefect para las 10:00 y 17:00 de `Europe/Madrid`.
Al arrancar con `--bootstrap`, intenta crear o usar el Parquet local y
sincronizarlo con PostgreSQL y Elasticsearch. Si falla una de esas dos
sincronizaciones iniciales, registra el error y aun así inicia la
programación. Por tanto, que el contenedor esté en ejecución no demuestra
que el corpus esté disponible.

El Markdown de noticias local está ignorado por Git: un clon nuevo puede tener
el corpus vacío. Para iniciar una ingesta sin esperar a la programación:

```bash
docker compose exec pipeline-scheduler python -m pipeline.flows.ingest_and_clean_flow --run-now --limit-per-media 2
```

El límite afecta a la extracción por medio, no garantiza un número de noticias:
pueden influir la disponibilidad de fuentes, el filtrado y las noticias ya
vistas. El flujo escribe Markdown local, publica referencias a esos ficheros
en Kafka y después <mark>ejecuta de forma acotada y secuencial el consumo de `raw.articles` (limpieza hacia `cleaned.articles` / `dlq.articles`) y de `cleaned.articles` antes de lanzar Polars (con validación de calidad `quality.py`).</mark> El flujo genera el Parquet y sincroniza
los resultados con PostgreSQL y Elasticsearch. Comprueba su salida y los logs
antes de volver a ejecutarlo. Los archivos generados se guardan bajo
`ingest/files/` y `ingest/logs/`, montados desde el host; no los borres sin
revisar su uso.

### Kafka y consumer

Compose levanta un broker Kafka KRaft de un solo nodo, sin autenticación ni
cifrado en la configuración incluida. El código crea los topics que faltan con
una partición y factor de replicación 1; no cambia los que ya existen. Los
nombres por defecto son `raw.articles`,
`cleaned.articles` <mark>y `dlq.articles`</mark>; se pueden cambiar con `KAFKA_RAW_TOPIC`,
`KAFKA_CLEANED_TOPIC` <mark>y `KAFKA_DLQ_TOPIC`</mark>. El consumer group por defecto es
`egia-markdown-cleaner` (`KAFKA_CLEANER_GROUP`).

Los mensajes no transportan el Markdown completo: contienen metadatos y rutas
al fichero del host (`raw_path` y `relative_path`), <mark>con esquema versionado (`schema_version: "1.0"`) y clave determinista `url_hash`.</mark> El productor y el consumer
necesitan por tanto ver el mismo volumen de `ingest/files/`. <mark>Dentro del flow Prefect, `consume-raw-and-clean-kafka` limpia en lote acotado y publica en `cleaned.articles`, y `consume-cleaned-articles-kafka` verifica `cleaned.articles` antes de Polars (la limpieza directa queda solo como respaldo explícito cuando `use_kafka=False`). El productor usa `acks=all` e `enable.idempotence=True`, y el consumer usa `enable.auto.commit=False`: confirma el *offset* manualmente solo tras entrega verificada por *callback* + `flush()` o tras enrutar a `dlq.articles` (*at-least-once* + idempotencia en PostgreSQL).</mark>

<mark>Si falla una entrega o la proporción de mensajes a DLQ supera `max_dlq_ratio` (0,25 por defecto), la tarea lanza una excepción para activar reintentos y *hooks* de Prefect y detener las cargas posteriores.</mark>

Para comprobar topics y actividad desde el contenedor del broker:

```bash
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:29092 --list
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:29092 --describe --topic raw.articles
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:29092 --describe --topic cleaned.articles
docker compose exec kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:29092 --list
docker compose exec kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:29092 --describe --group egia-markdown-cleaner
docker compose logs --tail=100 kafka pipeline-consumer pipeline-scheduler
```

La dirección anunciada para clientes del host es `localhost:${KAFKA_PORT:-9092}`
y el puerto se publica en `BIND_HOST` (por defecto `127.0.0.1`). Para clientes
desde otros equipos no basta con cambiar el bind: hay que configurar también
un listener anunciado que sea alcanzable desde esos clientes.

Comprobación de Elasticsearch desde el contenedor configurado:

```bash
docker compose exec pipeline-scheduler python -m storage.elastic.sync --check
```

La salida incluye `index_exists` y `chunk_doc_count`; este último cuenta
fragmentos, no artículos. Para sincronizar manualmente un Parquet ya generado:

```bash
docker compose exec pipeline-scheduler python -m storage.elastic.sync
```

Esta operación escribe en Elasticsearch y requiere el Parquet en
`ingest/files/processed/articles.parquet`, embeddings accesibles y permisos.
Por defecto omite artículos ya indexados: no es un procedimiento de
reindexación completa tras cambiar de modelo. Planifica una migración de
índice y valida la compatibilidad antes de cambiar embeddings.

## 5. Comprobar el sistema

Los ejemplos usan los puertos por defecto:

```bash
docker compose ps
curl -fsS http://127.0.0.1:8080/api/v1/health
curl -fsS http://127.0.0.1:8080/api/v1/news/media
docker compose exec pipeline-scheduler python -m storage.elastic.sync --check
```

1. Revisa `dependencies` en la respuesta de health. El estado global `ok`
   depende solo de Elasticsearch y embeddings. PostgreSQL o el redactor
   pueden estar degradados aunque el estado global sea `ok`.
2. En `postgres.detail.articles_count`, comprueba si existen artículos; en el
   resultado de Elasticsearch, comprueba índice y número de fragmentos.
   `google_fact_check: ok` solo indica que hay clave configurada, no que
   Google haya respondido correctamente.
3. Abre `http://127.0.0.1:8080/` y `http://127.0.0.1:8080/docs`. Ejecuta
   una [consulta de ejemplo](api.md#consulta-rag) relacionada con artículos
   realmente indexados y revisa sus fuentes, modo de síntesis y fact-check.
4. Comprueba Prefect en `http://127.0.0.1:4200/` desde el host, y los logs del
   scheduler y consumer. Puertos y direcciones cambian si se personalizan.

Una respuesta HTTP de health o un índice existente no prueban por sí solos que
la ingesta, la generación y la verificación funcionen de extremo a extremo.

## 6. Problemas frecuentes y privacidad

- **Servicio de modelo no sano o sin memoria:** revisa logs, dispositivo CDI,
  memoria GPU disponible, acceso a modelos y coexistencia con otras cargas.
  No detengas trabajos ajenos sin autorización.
- **Elasticsearch degradado o índice ausente:** comprueba red, autenticación,
  confianza TLS y permisos desde los contenedores; después revisa la ingesta.
- **PostgreSQL no configurado o inaccesible:** comprueba que es la base de
  egIA, no `nuq-postgres`, y que su host y puerto son alcanzables desde Docker.
- **Sin resultados:** puede no haber datos indexados, existir filtros demasiado
  restrictivos o no haber coincidencias. Una pregunta no activa el scraper.
- **Síntesis extractiva:** revisa `synthesis_mode` y el servicio LLM; el modo de
  respaldo no acredita que el modelo haya generado la respuesta.
- **Fact-check no configurado o con error:** revisa la clave y la conectividad;
  no encontrar verificaciones previas tampoco demuestra que una afirmación sea
  verdadera o falsa.

La API envía en segundo plano el contenido de cada petición de consulta a
`LOGSTASH_URL` <mark>tras aplicar redacción automática de PII (correo, IBAN, DNI/NIE, teléfono e IPv4) y hash seudonimizado con sal (`EGIA_LOG_SALT`), con retención cerrada de `QUERY_LOG_RETENTION_DAYS` (30 días por defecto) y purga mediante `make purge-logs` (`python -m api.services.privacy_security --purge`).</mark> Si `LOGSTASH_URL` no se configura, el código usa una dirección privada del
entorno original. Configura un destino apropiado y revisa acceso, retención y
tratamiento de datos antes de usar preguntas sensibles. Logstash, Kibana y
Metricbeat requieren despliegue y configuración independientes; sus archivos
incluidos deben adaptarse al entorno, no aplicarse sin revisión.

## 7. Persistencia, copias y parada

El Compose principal mantiene volúmenes para Kafka, Prefect y la caché
compartida de Hugging Face. PostgreSQL de egIA tiene un volumen independiente
en su propio Compose; Elasticsearch conserva sus datos en sus nodos externos.
Los archivos de ingesta están en el directorio montado del host.

Antes de cambios o migraciones, acuerda una política de copias: respaldo y
restauración probada de PostgreSQL, snapshots de Elasticsearch en un
repositorio configurado para ello y conservación del corpus y de los datos
operativos necesarios. Protege las copias y no incluyas secretos. La caché de
modelos puede necesitar descargarse de nuevo si se elimina.

Para detener los servicios del Compose principal sin eliminar volúmenes:

```bash
docker compose stop
```

PostgreSQL de egIA y el stack ELK son independientes y no se detienen con ese
comando. No utilices opciones de eliminación de volúmenes como parte de una
parada rutinaria.

## 8. Desarrollo y pruebas

El proyecto usa Python 3.12 en sus imágenes. Para trabajar localmente:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest tests/test_api.py -v
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest discover -s tests/evaluation -v
```

La suite incluye pruebas aisladas y algunas integraciones opcionales. Por
ejemplo, las pruebas de PostgreSQL requieren `EGIA_RUN_PG_TESTS=1` y una base
accesible; usa una base de pruebas dedicada, no datos de evaluación o
producción. Los benchmarks tienen dependencias y runtimes adicionales:
consulta sus [guías](README.md#evaluación-y-reproducibilidad).

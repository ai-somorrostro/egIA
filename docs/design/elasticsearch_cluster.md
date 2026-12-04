# Elasticsearch `egia` — topología, configuración y operación

## Estado

- **Estado**: plantilla/documentación inicial en repo. **No aplica cambios remotos**.
- **Cluster**: `egia` (Elasticsearch **9.5.5**).
- **Nodos ES**: `node-1`, `node-2`, `node-3` (ya configurados, según indicación del equipo).
- **Kibana**: host `kibana` (`<KIBANA_HOST>`).
- **Generación de embeddings/indexado futuro**: `clusteregia` (`<CLUSTEREGIA_HOST>`).
- **Puerto HTTP API**: `9200` (confirmado). `9300` se reserva para transporte interno entre nodos ES.

## Topología

| Rol | Host SSH | IP | Usuario | Puerto | Notas |
| --- | --- | --- | --- | --- | --- |
| Kibana / Postgres egIA | `kibana` | `<KIBANA_HOST>` | `<SSH_USER>` | 5601 Kibana (típico), 5432 Postgres | Postgres egIA ya desplegado aquí. |
| Elasticsearch | `node1` | `<ES_NODE_1_HOST>` | `<SSH_USER>` | 9200 HTTP, 9300 transporte | Nodo del cluster `egia`. |
| Elasticsearch | `node2` | `<ES_NODE_2_HOST>` | `<SSH_USER>` | 9200 HTTP, 9300 transporte | Nodo del cluster `egia`. |
| Elasticsearch | `node3` | `<ES_NODE_3_HOST>` | `<SSH_USER>` | 9200 HTTP, 9300 transporte | Nodo del cluster `egia`. |
| Embeddings/chunking (futuro) | `clusteregia` | `<CLUSTEREGIA_HOST>` | `<SSH_USER>` | N/A | Los MD limpios están aquí; tokenización/chunking y generación de embeddings se ejecutarán aquí. |

## SSH config (referencia local)

Añadir en `~/.ssh/config` del equipo que opere el clúster (no commitear claves ni secretos):

```sshconfig
Host kibana
  HostName <KIBANA_HOST>
  User <SSH_USER>

Host node3
  HostName <ES_NODE_3_HOST>
  User <SSH_USER>

Host node2
  HostName <ES_NODE_2_HOST>
  User <SSH_USER>

Host node1
  HostName <ES_NODE_1_HOST>
  User <SSH_USER>

Host clusteregia
  HostName <CLUSTEREGIA_HOST>
  User <SSH_USER>
```

## Artefactos en este repositorio

| Ruta | Propósito | Estado |
| --- | --- | --- |
| `.env.example` | Placeholders de ES/Kibana/clusteregia/embeddings. | Actualizado. |
| `storage/elastic/cluster/node-1.yml` | Plantilla declarativa ES 9.5.5 para node-1. | Plantilla, **no aplicada**. |
| `storage/elastic/cluster/node-2.yml` | Plantilla declarativa ES 9.5.5 para node-2. | Plantilla, **no aplicada**. |
| `storage/elastic/cluster/node-3.yml` | Plantilla declarativa ES 9.5.5 para node-3. | Plantilla, **no aplicada**. |
| `storage/elastic/mappings/articles_chunks.mapping.json` | Mapping base para chunks + `dense_vector`. | Borrador; `dims` pendiente del modelo. |
| `storage/elastic/templates/articles_chunks.template.json` | Index template para `egia-articles-chunks*`. | Borrador. |
| `storage/elastic/ilm/articles_chunks.ilm.json` | Política ILM placeholder. | Borrador. |

## Flujo de datos previsto (futuro)

1. El pipeline existente genera Markdown limpio en `ingest/files/cleaned/` y emite eventos Kafka `cleaned.articles`.
2. Los MD limpios están disponibles en **clusteregia**.
3. En **clusteregia** se ejecutará el proceso futuro de **chunking/tokenización + generación de embeddings** (modelo local, por definir).
4. El indexado en Elasticsearch se hará **cuando existan embeddings**: el worker enviará documentos chunk+vector por HTTP (`9200`) al cluster `egia`.
5. Kibana consumirá el índice para exploración/visualización.

> Decisión 5 resuelta: no hay problema de acceso a ficheros porque los MD y el proceso de tokenización/embeddings estarán en la misma máquina (`clusteregia`).

## Qué debes hacer tú para configurar/revisar los nodos ES

Los nodos ya existen. No sobrescribas su configuración sin revisar el estado actual. Estas plantillas son una base declarativa; adáptalas a la instalación real.

### 1. Comprobar estado actual del clúster

Desde un equipo con acceso a la red de los nodos (ajusta esquema/auth/TLS):

```bash
# Comprobar salud del clúster
curl -k -u '<user>:<password>' 'https://<ES_NODE_1_HOST>:9200/_cluster/health?pretty'

# Ver nodos
curl -k -u '<user>:<password>' 'https://<ES_NODE_1_HOST>:9200/_cat/nodes?v'

# Ver configuración efectiva de un nodo
curl -k -u '<user>:<password>' 'https://<ES_NODE_1_HOST>:9200/_nodes/node-1/settings?pretty'
```

Si usas API key:

```bash
curl -k -H 'Authorization: ApiKey <BASE64_API_KEY>' 'https://<ES_NODE_1_HOST>:9200/_cluster/health?pretty'
```

### 2. Revisar configuración en cada nodo

En cada nodo, revisa el fichero real (ruta típica en paquetes Linux):

```bash
ssh node1
sudo cp /etc/elasticsearch/elasticsearch.yml /etc/elasticsearch/elasticsearch.yml.bak.$(date +%F)
sudo diff -u /etc/elasticsearch/elasticsearch.yml ~/node-1.yml || true
```

Compara con la plantilla del repo `storage/elastic/cluster/node-1.yml`. **No copies a ciegas**: las rutas, certificados, keystore, roles y seguridad pueden diferir.

Puntos críticos a confirmar:

- `cluster.name` = `egia`.
- `node.name` coincide con el nodo real.
- `network.host` / `http.port` / `transport.port` correctos.
- `discovery.seed_hosts` contiene los 3 nodos por IP:9300.
- `cluster.initial_master_nodes` **solo** en bootstrap inicial de clúster nuevo; si el clúster ya está formado, déjalo comentado.
- Seguridad/TLS: ES 9.x trae seguridad activada por defecto; confirma certificados HTTP y transporte.
- `path.data` y `path.logs` según instalación real.

### 3. Aplicar cambios (solo si hace falta)

Si hay que ajustar configuración:

```bash
# En el nodo correspondiente
sudo nano /etc/elasticsearch/elasticsearch.yml
sudo systemctl daemon-reload
sudo systemctl restart elasticsearch
sudo systemctl status elasticsearch --no-pager
sudo journalctl -u elasticsearch -n 100 --no-pager
```

Hazlo **nodo a nodo**, comprobando que el clúster vuelve a green/yellow estable antes de tocar el siguiente.

### 4. Verificar tras cambios

```bash
curl -k -u '<user>:<password>' 'https://<ES_NODE_1_HOST>:9200/_cluster/health?pretty'
curl -k -u '<user>:<password>' 'https://<ES_NODE_1_HOST>:9200/_cat/nodes?v&h=name,ip,node.role,master,heap.percent,ram.percent,cpu,load_1m,disk.used_percent'
```

Estado esperado: `status` `green` (o `yellow` si réplicas no asignables, investigar).

### 5. Preparar índice para embeddings (cuando se defina el modelo)

Antes de indexar, cuando se conozca el modelo local en clusteregia:

1. Actualizar `EMBEDDING_MODEL`, `EMBEDDING_MODEL_VERSION`, `EMBEDDING_DIMS` en `.env` (no commitear `.env`).
2. Ajustar `dims` en `storage/elastic/mappings/articles_chunks.mapping.json` y `storage/elastic/templates/articles_chunks.template.json`.
3. Aplicar ILM (opcional pero recomendado):

```bash
curl -k -u '<user>:<password>' -X PUT 'https://<ES_NODE_1_HOST>:9200/_ilm/policy/egia-articles-chunks-policy' \
  -H 'Content-Type: application/json' \
  --data-binary @storage/elastic/ilm/articles_chunks.ilm.json
```

4. Aplicar index template:

```bash
curl -k -u '<user>:<password>' -X PUT 'https://<ES_NODE_1_HOST>:9200/_index_template/egia-articles-chunks-template' \
  -H 'Content-Type: application/json' \
  --data-binary @storage/elastic/templates/articles_chunks.template.json
```

5. Crear índice inicial (si no se usa data stream/rollover automático):

```bash
curl -k -u '<user>:<password>' -X PUT 'https://<ES_NODE_1_HOST>:9200/egia-articles-chunks' \
  -H 'Content-Type: application/json' \
  --data-binary @storage/elastic/mappings/articles_chunks.mapping.json
```

> Nota: el mapping JSON del repo incluye `_meta`; para crear índice directamente puede usarse como body `{"mappings": ..., "settings": ...}` o adaptar el payload. Validar el formato exacto antes de aplicar en producción.

## Variables de entorno

Definidas como placeholders en `.env.example`:

- `ES_NODE_1_HOST`, `ES_NODE_2_HOST`, `ES_NODE_3_HOST`: IPs de nodos ES.
- `ES_HTTP_PORT`: `9200`.
- `ES_SCHEME`: `https` (**confirmado**: la API HTTP en `9200` usa TLS con `certs/http.p12`). Use `ES_CA_CERT_PATH`/`ES_VERIFY_TLS` según el certificado disponible en el cliente.
- `ES_USERNAME` / `ES_PASSWORD` o `ES_API_KEY`: auth; no commitear valores.
- `ES_CA_CERT_PATH`, `ES_VERIFY_TLS`: verificación TLS.
- `ES_INDEX_ARTICLES`: nombre base del índice, por defecto `egia-articles-chunks`.
- `CLUSTEREGIA_HOST`, `CLUSTEREGIA_USER`: host donde estarán MD y proceso de embeddings.
- `EMBEDDING_MODEL`, `EMBEDDING_MODEL_VERSION`, `EMBEDDING_DIMS`, `EMBEDDING_BATCH_SIZE`, `EMBEDDING_DEVICE`: placeholders para la fase futura.

## Consideraciones de seguridad

- No commitear `.env`, credenciales, API keys, certificados privados ni dumps.
- No poner secretos en `storage/elastic/cluster/*.yml`; son plantillas.
- Usar TLS en HTTP (`9200`) y transporte (`9300`).
- Crear un usuario/API key de mínimo privilegio para el indexador futuro (permisos sobre `egia-articles-chunks*`, no admin de clúster).

## Qué hace falta para implementar embeddings (futuro)

Los MD limpios ya están en `clusteregia` y la tokenización/chunking se hará allí. El indexado en ES se hará cuando existan embeddings. Retención indefinida aplica **solo** al índice de embeddings/chunks (`egia-articles-chunks*`).

### 1. Modelo y entorno en `clusteregia`

- **Elegir modelo local** de embeddings (multilingüe/español, según calidad y recursos). Anotar nombre exacto en `EMBEDDING_MODEL`.
- **Fijar versión** (`EMBEDDING_MODEL_VERSION`) para poder reindexar cuando cambie el modelo.
- **Fijar dimensiones** (`EMBEDDING_DIMS`) y actualizar `dense_vector.dims` en `storage/elastic/mappings/articles_chunks.mapping.json` y `storage/elastic/templates/articles_chunks.template.json` antes de crear el índice.
- **Dependencias Python** en un entorno aislado en clusteregia (no inflar el pipeline base): cliente ES (`elasticsearch>=9,<10`), librería de embeddings (p. ej. `sentence-transformers`/`transformers`+`torch`), y utilidades de chunking/tokenización.
- **Hardware**: confirmar si clusteregia tiene GPU/CUDA; configurar `EMBEDDING_DEVICE=cuda` o `cpu` y `EMBEDDING_BATCH_SIZE` acorde.

### 2. Chunking/tokenización

- Definir estrategia de chunking sobre MD limpio (tamaño máximo, solape, separadores por párrafo/título, preservación de frontmatter como metadata).
- Generar `chunk_id` estable: recomendado `article_id:chunk_index` o hash determinista.
- Incluir metadata por chunk: `article_id`, `media`, `topic`, `section`, `title`, `url`, `published_at`, `source_path`, `chunk_index`, `chunk_text`, `word_count`.

### 3. Indexado en Elasticsearch (HTTPS, puerto 9200)

- **Auth/TLS**: crear usuario/API key de mínimo privilegio para `egia-articles-chunks*` (write/create/index/read según necesidad; no admin). Configurar `ES_SCHEME=https`, `ES_HTTP_PORT=9200`, `ES_CA_CERT_PATH` o `ES_VERIFY_TLS` según el certificado de `certs/http.p12`/CA disponible en el cliente.
- **Crear ILM/template/índice** con los comandos del apartado 5, usando los `dims` reales del modelo.
- **Idempotencia**: usar `_id` determinista, p. ej. `{article_id}:{chunk_index}:{embedding_version}` o hash equivalente, para evitar duplicados en reintentos/backfills.
- **Bulk API**: indexar en lotes, manejar `429`/timeouts con backoff, y no confirmar offsets Kafka hasta que el bulk se haya persistido correctamente.

### 4. Worker/servicio en `clusteregia`

- Implementar worker (p. ej. `rag/embeddings/` o `rag/indexer/`) que:
  - consuma `cleaned.articles` desde Kafka (nuevo consumer group, ej. `egia-embedding-indexer`) para near-real-time;
  - soporte backfill/reconcile desde `ingest/files/cleaned/`;
  - genere embeddings en lotes y haga bulk index a ES.
- Despliegue: Dockerfile + compose propio en clusteregia (patrón similar a `docker/postgres/docker-compose.yml`), con acceso a Kafka, a ES `9200` por HTTPS, y al directorio de MD limpios.
- Configurar logging, métricas básicas (docs/chunks indexados, fallos, latencia) y healthcheck.

### 5. Validación

- **Smoke test**: crear índice, indexar un chunk de prueba, consultar `_count` y hacer búsqueda kNN.
- **Idempotencia**: reindexar el mismo artículo no duplica documentos.
- **Calidad**: validar recuperación kNN con consultas reales en español.
- **Kibana**: crear data view sobre `egia-articles-chunks*` y dashboard básico de volumen/medios/fechas.

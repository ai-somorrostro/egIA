# Elasticsearch `egia` — topología, configuración y operación

## Estado

- Las plantillas describen la topología de referencia del proyecto; no aplican cambios remotos ni instalan el clúster.
- La configuración documentada utiliza el clúster `egia`, Elasticsearch **9.5.5**, tres nodos y Kibana en un host independiente. Comprueba los hosts y la versión de tu instalación.
- El pipeline actual genera embeddings mediante vLLM e indexa fragmentos en Elasticsearch. Consulta [modelos](../models/modelos-seleccionados.md) y [despliegue](../despliegue.md).
- El puerto HTTP de referencia es `9200`; `9300` se reserva para transporte entre nodos.

## Topología

| Rol | Host SSH | IP | Usuario | Puerto | Notas |
| --- | --- | --- | --- | --- | --- |
| Kibana / Postgres egIA | `kibana` | `<KIBANA_HOST>` | `<SSH_USER>` | 5601 Kibana (típico), 5432 Postgres | Topología de referencia; verificar en el entorno. |
| Elasticsearch | `node1` | `<ES_NODE_1_HOST>` | `<SSH_USER>` | 9200 HTTP, 9300 transporte | Nodo del cluster `egia`. |
| Elasticsearch | `node2` | `<ES_NODE_2_HOST>` | `<SSH_USER>` | 9200 HTTP, 9300 transporte | Nodo del cluster `egia`. |
| Elasticsearch | `node3` | `<ES_NODE_3_HOST>` | `<SSH_USER>` | 9200 HTTP, 9300 transporte | Nodo del cluster `egia`. |
| Pipeline y embeddings | `clusteregia` | `<CLUSTEREGIA_HOST>` | `<SSH_USER>` | Según Compose | Host de referencia para pipeline y servicios vLLM. |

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
| `storage/elastic/mappings/articles_chunks.mapping.json` | Mapping base para chunks + `dense_vector`. | Usado por el sincronizador al crear el índice. |
| `storage/elastic/templates/articles_chunks.template.json` | Index template para `egia-articles-chunks*`. | Instalación intentada por el sincronizador. |
| `storage/elastic/ilm/articles_chunks.ilm.json` | Política ILM. | Instalación intentada por el sincronizador. |

## Flujo de datos actual

1. El pipeline limpia Markdown, publica eventos Kafka y consolida los artículos con Polars en Parquet.
2. [`storage.elastic.sync`](../../storage/elastic/sync.py) lee el Parquet, divide artículos en fragmentos y solicita embeddings a vLLM.
3. El sincronizador prepara el índice cuando es necesario e indexa los fragmentos y vectores mediante la API bulk de Elasticsearch.
4. La API consulta el índice y Kibana puede utilizarlo para exploración. El indexado forma parte del flujo Prefect y de la sincronización manual; no se describe aquí un worker de embeddings que consuma directamente `cleaned.articles`.

## Qué debes hacer tú para configurar/revisar los nodos ES

Esta sección presupone nodos ya instalados. No sobrescribas su configuración sin revisar el estado actual. Estas plantillas son una base declarativa; adáptalas a la instalación real. Los ejemplos con `-k` desactivan la verificación TLS y solo sirven como diagnóstico controlado: en operación normal utiliza una CA o huella confiable, y no escribas credenciales reales en comandos ni historiales.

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

### 5. Preparar y comprobar el índice

El sincronizador usa por defecto `egia-articles-chunks` y vectores de 1024
dimensiones. Al sincronizar intenta instalar la política ILM y la plantilla,
y crea el índice con el mapping configurado si no existe. Necesita permisos
adecuados; los fallos de ILM o plantilla se registran como advertencias.
No cambia el mapping de un índice ya existente.

Desde el Compose principal, comprueba el clúster y el índice:

```bash
docker compose exec pipeline-scheduler python -m storage.elastic.sync --check
```

Consulta la [primera ingesta y sincronización](../despliegue.md#4-primera-ingesta-y-datos)
para los pasos y requisitos. Cambiar modelo, formato o dimensiones requiere
planificar un índice compatible y su reindexación; no basta con modificar una
variable en un índice con datos.

## Variables de entorno

Definidas como placeholders en `.env.example`:

- `ES_NODE_1_HOST`, `ES_NODE_2_HOST`, `ES_NODE_3_HOST`: IPs de nodos ES.
- `ES_HTTP_PORT`: `9200`.
- `ES_SCHEME`: normalmente `https`; configura `ES_CA_CERT_PATH` o `ES_SSL_ASSERT_FINGERPRINT` según el certificado accesible al cliente.
- `ES_USERNAME` / `ES_PASSWORD` o `ES_API_KEY`: auth; no commitear valores.
- `ES_CA_CERT_PATH`, `ES_VERIFY_TLS`: verificación TLS.
- `ES_INDEX_ARTICLES`: nombre base del índice, por defecto `egia-articles-chunks`.
- `CLUSTEREGIA_HOST`, `CLUSTEREGIA_USER`: referencias al host de la topología documentada.
- `EMBEDDING_MODEL`, `EMBEDDING_MODEL_VERSION`, `EMBEDDING_DIMS`, `EMBEDDING_BATCH_SIZE`: configuración del servicio y cliente de embeddings.

## Consideraciones de seguridad

- No commitear `.env`, credenciales, API keys, certificados privados ni dumps.
- No poner secretos en `storage/elastic/cluster/*.yml`; son plantillas.
- Usar TLS en HTTP (`9200`) y transporte (`9300`).
- Usar credenciales con los permisos mínimos necesarios para las operaciones de lectura, escritura, creación y monitorización que realmente se utilicen.

## Validación y cambios de modelo

Comprueba el estado del clúster, el índice y el número de fragmentos mediante
el comando anterior. Después realiza una consulta real a la [API](../api.md)
y revisa las fuentes. El [catálogo de consultas](../../storage/elastic/queries/README.md)
ofrece ejemplos adicionales para explorar el índice.

El indexador omite por defecto artículos ya presentes. Antes de cambiar el
modelo o su configuración, evalúa compatibilidad, copia o snapshot, creación
de un índice nuevo, reindexación y validación de recuperación. La coincidencia
de dimensiones no garantiza compatibilidad entre modelos.

# egIA

Factchecking AI powered

## Modelos seleccionados

Nemotron 3.5 es el modelo predeterminado de embeddings y Qwen3-8B Q6_K es el
modelo elegido para el servicio de redacción. La selección y sus límites se
documentan en [modelos seleccionados](docs/models/modelos-seleccionados.md).

## Bases del proyecto

Descripción funcional del sistema **egIA** (fact-checking asistido por IA):
ingesta de noticias, resolución de consultas y generación del informe diario.

### 1. Ingesta de noticias (scraper)

El scraper se ejecuta **2 veces al día** y recoge **todas las noticias de todos
los periódicos disponibles**.

| Ejecución | Hora  |
| ---------- | ----- |
| Mañana    | 10:00 |
| Tarde      | 17:00 |

### 2. Flujo de resolución de una consulta

1. El agente recibe la pregunta del usuario y **revisa primero la base de datos
   local**.
2. Si **no** encuentra la noticia, responde al usuario con el mensaje
   *"Buscando en internet"* y **llama al scraper**.
3. Espera a que el scraper descargue y, a continuación, **vuelve a revisar la
   base de datos**.
4. Cuando la noticia ya está en la base de datos, **llama a la API de
   Fact Checking** y guarda la información del fact check de esa noticia.

```mermaid
sequenceDiagram
    participant U as Usuario
    participant A as Agente
    participant DB as Base de datos local
    participant S as Scraper
    participant F as API Fact Checking

    U->>A: Pregunta
    A->>DB: Buscar noticia
    alt Noticia encontrada
        DB-->>A: Resultado
    else No encontrada
        A->>U: "Buscando en internet"
        A->>S: Ejecutar descarga
        S->>DB: Insertar noticias
        A->>DB: Volver a buscar
        DB-->>A: Resultado
    end
    A->>F: Consultar fact check
    F-->>A: Información del fact check
    A->>DB: Guardar fact check
    A-->>U: Respuesta
```

### 3. Caso sin resultados

Si tras la búsqueda **no se encuentra nada relacionado**:

- El agente responde al usuario:
  *"No he encontrado ninguna noticia relacionada, podrías indicarme la fuente"*.
- Además, **genera un aviso a los desarrolladores**.

### 4. Informe diario

Se genera un **informe diario** que incluye:

- Las **noticias del día**.
- Una sección **"burrada del día"**, construida con información extraída de
  **redes sociales de cuentas relevantes** (otras).

## Cómo levantar Firecrawl

El servicio de scraping (**Firecrawl**) está configurado con Docker Compose en [`docker-compose.yml`](docker-compose.yml) usando las imágenes oficiales, así que no hace falta clonar su repositorio aparte.

### 1. Crear el archivo `.env`

```bash
cp .env.example .env
```

*(Con los valores por defecto ya funciona; edita `.env` solo si necesitas cambiar el puerto o añadir claves opcionales.)*

### 2. Arrancar los contenedores

```bash
docker compose up -d
```

### 3. Comprobar que responde

```bash
docker compose ps
curl -s http://localhost:3002/v2/scrape \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com","formats":["markdown"]}'
```

### 4. Parar los contenedores

```bash
docker compose down
```

## Pipeline automático (Kafka + Prefect + limpieza RAG + Polars + PostgreSQL)

El servicio de orquestación, streaming y almacenamiento estructurado se levanta con el mismo `docker compose up -d`:

- **Prefect Server / UI**: `http://localhost:4200` (despliegue `egia-daily-10-17-madrid` programado a las **10:00** y **17:00** `Europe/Madrid`).
- **Kafka (KRaft)**: `localhost:9092` con los topics `raw.articles` y `cleaned.articles`.
- **Consumer (`pipeline-consumer`)**: escucha `raw.articles`, ejecuta [`pipeline/processing/clean_markdown.py`](pipeline/processing/clean_markdown.py), guarda los `.md` limpios en `ingest/files/cleaned/` y publica eventos en `cleaned.articles`.
- **PostgreSQL (`egia-postgres`)**: desplegado en el nodo `kibana` (`${EGIA_POSTGRES_HOST}:5432`, base `egia`) mediante la imagen [`docker/postgres/Dockerfile`](docker/postgres/Dockerfile) y [`docker/postgres/docker-compose.yml`](docker/postgres/docker-compose.yml), inicializado automáticamente desde [`storage/postgres/init/01_schema.sql`](storage/postgres/init/01_schema.sql) y [`storage/postgres/init/02_seed_catalogs.sql`](storage/postgres/init/02_seed_catalogs.sql). Tras la limpieza y deduplicación en Polars, `pipeline-scheduler` y [`storage/postgres/db.py`](storage/postgres/db.py) persisten los datos en ese nodo remoto.
- **Ejecución manual inmediata del flujo**:

```bash
docker compose exec pipeline-scheduler python -m pipeline.flows.ingest_and_clean_flow --run-now --limit-per-media 2
```

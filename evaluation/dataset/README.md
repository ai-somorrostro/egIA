# Preparación del corpus

## Disponibilidad del corpus

Los artículos Markdown de `data/` son datos locales y no están versionados. Una
clonación nueva necesita una copia del corpus original en las mismas rutas para
reproducir la instantánea, ejecutar el benchmark y completar las pruebas que
comprueban la evidencia de las anotaciones. Por ahora no hay una ubicación
compartida del corpus documentada en el repositorio.

La instantánea versionada identifica los artículos mediante hashes, pero no
sustituye sus archivos originales. El benchmark verifica que los bytes locales
coincidan con esos hashes antes de ejecutarse.

## Crear una instantánea

Desde la raíz del repositorio, ejecuta:

```bash
python3 -m evaluation.dataset.snapshot
```

El comando lee los Markdown de `data/` y escribe
`evaluation/dataset/corpus-snapshot.json`. Para usar otras rutas:

```bash
python3 -m evaluation.dataset.snapshot --data-dir RUTA_CORPUS --output RUTA_SALIDA
```

Cada artículo se identifica por el SHA-256 de sus bytes originales. Los archivos
con bytes idénticos comparten una entrada, que conserva todas las rutas y fuentes.
El identificador de instantánea se calcula sobre la lista canónica de artículos;
no incluye la hora de ejecución. El manifiesto registra el número de archivos
fuente y de artículos únicos. La generación no modifica los Markdown originales.

Para el corpus predeterminado se aplica `exclusions.json`: cada exclusión
revisada identifica el contenido por su hash y explica el motivo. El manifiesto
conserva los metadatos de los artículos excluidos, el número total de archivos
del corpus y `original_snapshot_id`, además del identificador de la
instantánea elegible. Un hash excluido que no exista hace fallar la generación,
salvo que la exclusión incluya explícitamente `historical_article` con los
metadatos conservados de ese artículo. En ese caso se incorpora dicha entrada
histórica al cálculo de `original_snapshot_id` y se señala `source_missing` en
el manifiesto; el número de archivos del corpus solo incluye archivos presentes.
Los bytes ausentes no se pueden volver a verificar a partir de esos metadatos.
Si reaparece la ruta con contenido distinto, o el artículo reaparece con
metadatos diferentes, la generación falla y requiere revisión.
Con un `--data-dir` distinto no se aplica esta lista automáticamente; puede
especificarse otra mediante `--exclusions RUTA_JSON`.

La lista requiere revisión manual cuando se incorpora contenido: la presencia
de un vídeo no excluye por sí sola un artículo con texto periodístico. Los
registros anteriores de parejas excluidas se conservan en
`excluded-records.json`, fuera de los juicios y propuestas elegibles. La
procedencia de revisiones anteriores mantiene la instantánea en que se
realizaron; `eligible_snapshot_id` identifica la instantánea actual.

## Fechas editoriales

Cada artículo contiene `dates.published`, `dates.updated` y `dates.editorial`.
Los campos de fecha disponibles conservan `original`, `normalized`, `precision`,
`timezone` y `provenance`. La fecha normalizada usa ISO 8601; si la fuente no
indica zona horaria, no se añade ninguna. Los valores no interpretables se
conservan con `normalized: null` y `precision: "unknown"`. La ausencia se
representa con `null`.

La fecha editorial utiliza una actualización verificable; si no hay una
actualización normalizable, utiliza la publicación verificable. Los valores que
solo contienen una hora se conservan como tales, pero no se usan para ordenar.
El campo `created` no se considera fecha editorial ni se usa como sustituto.
La publicación se obtiene del front matter y, cuando este está vacío, del
byline editorial explícito de G24.

Ejemplos comprobados en el corpus:

- 20minutos incluye `published: 2026-11-16` y `created: 2026-11-25`; se conserva
  la fecha de publicación, no la fecha de captura.
- EITB usa `25/11/2026 - 11:01` en `published`; se normaliza con precisión de
  minuto y sin inventar una zona horaria.
- G24 deja `published` vacío, pero su byline indica `26/11/2026 08:01` y la
  actualización `26/11/2026 11:24`; ambas procedencias se registran por separado.
- Antena 3 puede indicar `Actualizado a las 21:42` sin incluir el día. Se
  conserva la hora, pero la publicación sigue siendo la fecha editorial
  utilizable; no se infiere el día a partir de `created`.

## Revisión de incidencias

Antes de usar la instantánea, revisa las entradas cuya fecha tenga
`normalized: null`, su `provenance` y su valor original. No conviertas fechas
ambiguas, incompletas o relativas en fechas exactas sin una fuente verificable.
Las fechas sin zona horaria conservan esa limitación. Para repetir las pruebas
de generación y extracción:

```bash
python3 -m unittest discover -s tests/evaluation -v
```

## Formato de anotaciones

Las colecciones de anotación se representan como listas JSON y se validan con
`validate_annotations` en `annotations.py`: `events.json`, `queries.json`,
`approaches.json` y `judgments.json`.

- Los eventos tienen `event_id`, `title` y una partición `calibration` o
  `evaluation`.
- Las consultas tienen `query_id`, `event_id` y `text`.
- Los enfoques tienen `approach_id` y `label`.
- Cada juicio identifica un par `query_id`/`article_id`, una lista de
  `approaches` y un `review_status`.

`review_status` distingue `human_reviewed`, `ai_reviewed` y `unreviewed`.
`unreviewed` exige `relevance: null` y una lista de enfoques vacía. Los dos
estados revisados exigen `relevance: 0` para un artículo no relevante o
`relevance: 1` para uno relevante; un juicio relevante debe tener al menos un
enfoque. `ai_reviewed` también exige `review_provenance` con asistente, versión
del modelo, versión y hash de la instrucción e instantánea. Un juicio automático
nunca se presenta como revisado por una persona ni como gold humano. Por tanto,
un artículo no juzgado nunca se confunde con uno revisado como no relevante. Los
identificadores referenciados deben existir y no puede repetirse un evento,
consulta, enfoque ni par consulta-artículo.
`complete_judgment_matrix` materializa todos los pares consulta-artículo y
representa explícitamente los que aún no se han revisado como `unreviewed`.

Las propuestas de anotación se guardan por separado en `proposals.json`. Cada
registro incluye la pareja consulta-artículo, relevancia y enfoques propuestos,
evidencia con ruta del corpus y procedencia de la propuesta. `ai_review: null`
significa que la revisión automática sigue pendiente. Una revisión completada
se guarda en `ai_review`, separada de `human_review`, e incluye decisión,
revisor, relevancia, enfoques, evidencia del texto completo y razonamiento. La
procedencia de revisión se registra separada de la procedencia de la propuesta.
El revisor automático debe leer el artículo completo y no usar salidas de los
candidatos de embeddings. `reviewed_judgments_from_proposals` convierte las
revisiones completadas y conserva si cada juicio es `human_reviewed` o
`ai_reviewed`, incluida la procedencia automática. Los resultados automáticos
deben presentarse como tales, no como etiquetas gold humanas.

Las revisiones adicionales de parejas que no tenían propuesta se guardan en
`additional-reviews.json`, con relevancia, enfoques, evidencia, razonamiento y
procedencia del lote o de la revisión. No se inventa una propuesta previa; el
juicio correspondiente conserva esa procedencia y estado `ai_reviewed`.

Una consulta candidata solo se identifica como «sin respuesta según la
revisión automática» cuando todas sus parejas con artículos elegibles tienen
estado `ai_reviewed` y relevancia no relevante, con evidencia validada. Esta
conclusión no equivale a una ausencia confirmada por una persona. Una propuesta
pendiente o un artículo no juzgado impiden esa conclusión.

Los acontecimientos se asignan íntegramente a `calibration` o `evaluation`.
La separación se comprueba por identificador de acontecimiento, no por
consulta, para evitar que consultas distintas del mismo hecho filtren
información entre particiones.

La limpieza y fragmentación común se implementan en `preprocessing.py`. Cada
fragmento conserva `article_id`; los límites se comprueban contra todos los
contadores de tokenizador suministrados, incluidos sus prefijos y tokens
especiales configurados por el adaptador.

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

## Preparación provisional de fase 1

El [manifiesto candidato](phase1-candidate-split.json) distribuye los artículos
por fecha editorial y pone en cuarentena los anteriores al test que tengan
algún juicio positivo, humano o automático, para una consulta de evaluación.
No se copian artículos. Sus grupos **no están aprobados para entrenar**:
la fecha no acredita la disponibilidad histórica del contenido, no se ha
verificado la independencia por evento ni los duplicados cercanos, y algunos
positivos automáticos son erróneos. La ausencia de una señal de cuarentena no
demuestra ausencia de fuga. Las consultas de test candidatas ya se han usado en
el benchmark y no constituyen un test final independiente.

Para regenerar el manifiesto sin sobrescribir el existente, elegir una ruta nueva:

```bash
python3 -B -m evaluation.dataset.temporal_split --output RUTA_NUEVA.json
```

El [manifiesto candidato revisado](phase1-candidate-split-v2.json) añade una
cuarentena propagada desde los [eventos conocidos](phase1-known-event-groups.json).
Para reproducirlo, usar una ruta nueva:

```bash
python3 -B -m evaluation.dataset.temporal_split --known-event-groups --output RUTA_NUEVA.json
```

La agrupación conocida es parcial, no un control exhaustivo de eventos ni de
duplicados. La separación sigue bloqueada para entrenar.

El manifiesto incluye los SHA-256 de las entradas. El comando necesita los
archivos JSON de anotaciones, pero no lee los Markdown ni comprueba sus hashes.
Los bloqueos y pasos para resolverlos están en el
[plan de fine-tuning](../../docs/benchmarks/plan-finetuning-embeddings.md).

Para obtener únicamente estadísticas agregadas del PostgreSQL de artículos
sin exportar textos, consulta el comando y las limitaciones del
[plan de fine-tuning](../../docs/benchmarks/plan-finetuning-embeddings.md#diagnóstico-realizado).

## Inventario candidato de PostgreSQL

El inventario local `evaluation/results/postgres-candidates-20261217.json`
contiene referencias a las filas actuales de PostgreSQL, metadatos, huellas
SHA-256 y señales de calidad; **no contiene títulos ni cuerpos**. Está
ignorado por Git y puede no existir en otros entornos. No es un conjunto de
entrenamiento: no se han confirmado derechos, eventos ni pares y no hay
particiones o etiquetas.

Para generar otro inventario en este entorno, usando una **ruta nueva**:

```bash
set -o noclobber
umask 077
sudo -A docker exec -i egia-ingest-pipeline-scheduler-1 \
  python -B - < evaluation/dataset/postgres_candidates.py \
  > evaluation/results/postgres-candidates-NUEVO.json
python3 -B -m evaluation.dataset.postgres_candidates \
  --verify evaluation/results/postgres-candidates-NUEVO.json
```

La extracción utiliza una transacción de solo lectura y `REPEATABLE READ`.
El comando de verificación comprueba la integridad del archivo, no que la
base conserve todavía los mismos textos. `body_sha256` identifica el cuerpo;
`content_sha256` identifica la representación JSONB PostgreSQL del título,
descripción, cuerpo y URL. Las filas pueden cambiar o desaparecer: las huellas
permiten detectar diferencias al volver a consultar, pero no recuperar una
versión antigua ni probar su disponibilidad histórica. Las señales de fecha
son motivos de revisión, no errores confirmados. No cargar este inventario
como pares de entrenamiento ni presentar un split temporal sin revisar eventos.

### Muestra de 100 artículos

`evaluation/results/postgres-candidates-100-20261217.json` contiene una
muestra reproducible del inventario anterior, también ignorada por Git. El
muestreo reserva al menos un artículo por medio y reparte el resto
proporcionalmente; dentro de cada medio ordena por el SHA-256 de la semilla
`42`, un byte nulo y el identificador de artículo. Excluye artículos con
señales de fechas contradictorias, publicación o captura ausente, y cuerpos
idénticos. La ausencia de fecha de modificación no se trata como exclusión.
El manifiesto conserva la huella del inventario original y las razones de
exclusión; sus conteos de exclusión pueden solaparse.

Para repetir con una ruta de salida nueva:

```bash
python3 -B -m evaluation.dataset.sample_postgres_candidates \
  --input evaluation/results/postgres-candidates-20261217.json \
  --output evaluation/results/postgres-candidates-100-NUEVO.json
python3 -B -m evaluation.dataset.postgres_candidates \
  --verify evaluation/results/postgres-candidates-100-NUEVO.json
```

La muestra no garantiza independencia por evento ni descarta duplicados
aproximados; tampoco contiene textos, permisos, pares ni un split. Su tamaño
solo permite plantear un piloto pequeño: será necesario reservar evaluación
independiente sin entrenar con sus eventos.

### Preparación y comprobación de la muestra

El registro local `evaluation/results/phase1-review-100-20261217.json` se ha
creado con todos los artículos pendientes. Está ignorado por Git y solo
contiene identificadores, huellas y campos de revisión, no textos. No exige
revisar manualmente todas las consultas: permite registrar revisiones de
eventos y derechos, individualmente o mediante el procedimiento que acuerde
el equipo. Se pueden excluir artículos, indicando el motivo.

Para comprobar ese registro:

```bash
python3 -B -m evaluation.dataset.phase1_review \
  --inventory evaluation/results/postgres-candidates-100-20261217.json \
  --check evaluation/results/phase1-review-100-20261217.json
```

Devuelve código 1 mientras falten asignaciones, referencias de derechos,
revisiones de evento o exista un evento o cuerpo idéntico entre train y
validación. Las referencias de autorización son declaraciones que debe
verificar el responsable; el programa no determina su validez jurídica ni
detecta todos los eventos relacionados o duplicados aproximados. Aunque esas
comprobaciones pasen, no certifica que el entrenamiento esté listo: faltan
pares, test independiente y paridad del modelo. Para crear otro registro,
reemplaza `--check` por `--create RUTA_NUEVA.json`.

El registro original sigue pendiente. Tras la confirmación del usuario de que
las fuentes de la muestra están autorizadas para train y evaluación, se creó
la copia local
`evaluation/results/phase1-review-100-20261217-rights-confirmed.json`; conserva
esa declaración como referencia, pero no es una verificación jurídica
independiente. El paquete
`evaluation/results/phase1-event-review-packet-100-20261217.json` contiene
titulares, URLs y metadatos, sin cuerpos, y sirve para que una persona revise
eventos, duplicados y calidad. Los hashes de los 100 registros coincidieron
con la consulta de solo lectura a PostgreSQL; esto no acredita disponibilidad
histórica ni completa la revisión.

La revisión asistida v3 está en
`evaluation/results/event-annotations-100-20261217-ai-review-v3.json` y
`evaluation/results/phase1-review-100-20261217-ai-event-review-v3.json`.
Clasifica los 100 candidatos en seis grupos de evento (21 artículos), 68
singleton provisionales y 11 exclusiones de supervisión por eventos. Los
singleton significan únicamente que no se encontró otra cobertura clara en
esta muestra; no son positivos ni negativos. Las exclusiones no impiden usar
esos artículos en el índice general.

El generador produce
`evaluation/results/event-pair-candidates-100-20261217-ai-review-v3.json`:
68 pares positivos candidatos y tres negativos candidatos. Todas las
asignaciones son propuestas de IA basadas en titulares y leads, no juicios
humanos; el fichero no materializa pasajes ni está listo para entrenamiento.

La partición v6 está en
`evaluation/results/phase1-review-100-20261217-ai-event-review-partitioned-v6.json`.
De los 89 artículos elegibles asigna 53 a train, 18 a validation y 18 a test;
los otros 11 siguen excluidos. Las proporciones aproximan 60/20/20 y cada
grupo de evento candidato queda en una única partición. La asignación de
grupos es explícita; los singleton restantes se ordenan por el SHA-256 de la
semilla `42`, un byte nulo y el ID, y se reparten según la mayor cuota
pendiente proporcional. Los negativos ya identificados permanecen en sus
particiones anteriores.

El chequeo de metadatos no detecta eventos candidatos ni cuerpos idénticos
entre particiones, pero no descarta eventos relacionados o duplicados
aproximados: los grupos son propuestas de IA. El test es retrospectivo y sus
artículos y anotaciones ya se observaron durante la preparación anterior; no
es ciego ni prospectivo. Aún se necesita un test prospectivo independiente.
Los porcentajes se aplican a artículos, no a tripletes ni a eventos.

### Pasajes y tripletes candidatos

`evaluation/dataset/prepare_training_data.py` vuelve a leer los artículos de
train y validation desde PostgreSQL en una transacción `REPEATABLE READ READ ONLY`.
Antes de conservar los resultados, compara `body_sha256` y `content_sha256`
contra el inventario congelado. Usa el cleaner y chunker de producción
(`clean_markdown_body` y `chunk_markdown_article`), y no guarda los cuerpos
originales.

La ejecución v2 produjo 176 pasajes de 71 artículos y 124 tripletes
candidatos: 96 train y 28 validation. No incluye artículos de test. Cada
triplete apunta a un pasaje positivo y uno negativo, conserva evidencia y procedencia, y está marcado como
candidato asistido por IA, no como juicio humano. El primer chunk de cada
artículo se usa como pasaje; los distractores de otro tema son fáciles y pueden
no ser útiles para entrenar. Los ficheros locales se guardan con permisos
restrictivos y están ignorados por Git:

- `evaluation/results/training-passages-100-20261217-v2.json`
- `evaluation/results/training-triplets-100-20261217-ai-candidate-v2.json`

Los archivos v1 anteriores incluían artículos ahora asignados a test; no deben
usarse con la partición v6.

Para validar referencias, hashes y particiones:

```bash
python3 -B -m evaluation.dataset.validate_training_pairs \
  --inventory evaluation/results/postgres-candidates-100-20261217.json \
  --review evaluation/results/phase1-review-100-20261217-ai-event-review-partitioned-v6.json \
  --pairs evaluation/results/training-triplets-100-20261217-ai-candidate-v2.json \
  --passages evaluation/results/training-passages-100-20261217-v2.json
```

El validador permite tripletes en train o validation, exige que consulta,
positivo y negativo permanezcan en la misma partición y comprueba que las
referencias correspondan a pasajes con hashes íntegros.

Antes de usar la muestra, comprobar que sus filas siguen presentes y que su
contenido y metadatos no han cambiado en PostgreSQL:

```bash
set -o pipefail
sudo -A docker exec -i egia-ingest-pipeline-scheduler-1 \
  python -B - < evaluation/dataset/postgres_candidates.py |
  python3 -B -m evaluation.dataset.compare_postgres_candidates \
    --selected evaluation/results/postgres-candidates-100-20261217.json
```

La comparación consulta un inventario actual de solo lectura y devuelve código
1 si falta o cambia un artículo seleccionado. Una coincidencia de hashes no
guarda una copia histórica ni acredita derechos.

### Formato y comprobación de pares de entrenamiento

Cuando existan derechos y una revisión completa, el validador
`python3 -B -m evaluation.dataset.validate_training_pairs` acepta tres rutas:
`--inventory`, `--review` y `--pairs`. El archivo de pares tiene
`schema_version: 1`, `inventory_records_sha256` igual al inventario y una lista
`pairs`. Cada elemento requiere `query_id`, `query_text`, `event_id`,
`positive_article_id`, `negative_article_id`, `positive_evidence`,
`negative_evidence` y `reviewer`, todos no vacíos. Las evidencias son
referencias auditables, no pruebas verificadas automáticamente. `query_text`
puede contener texto protegido: no prepararlo con contenido real hasta contar
con la autorización correspondiente.

El validador exige una revisión de metadatos completa, artículos positivos y
negativos en la partición de la consulta y eventos distintos, coherencia por
consulta y ausencia de tripletes repetidos. Con `--passages`, también comprueba
las referencias y SHA-256 de los textos. No prueba que la evidencia sea
correcta, no detecta todos los eventos relacionados ni valida permisos
jurídicamente.

### Candidatos locales de eventos y pares

`build_event_pair_candidates.py` construye referencias candidatas a partir de
un inventario verificado y anotaciones asociadas a su hash. Acepta `event_groups`
para eventos con varios artículos, `event_singletons` para asignaciones
provisionales de un solo artículo y `excluded_articles` para material no apto
para supervisión por eventos. Puede propagar `partition` (`train`,
`validation` o `test`) a los grupos, singleton y pares candidatos, y verifica
que cada par negativo anotado pertenezca a la misma partición. Los singleton y las
exclusiones no crean pares; los candidatos negativos deben anotarse aparte.

Las anotaciones y los candidatos de pares están en `evaluation/results/`,
ignorado por Git; esos ficheros de metadatos no incluyen titulares ni cuerpos.
La consulta de PostgreSQL comprobó las huellas antes de inspeccionar
localmente los titulares y algunos cuerpos. Los grupos, singleton y negativos
son propuestas del asistente, no juicios humanos. Un singleton no demuestra
que no haya otras coberturas del evento fuera de la muestra, y no debe usarse
como negativo sin revisión. Los pares titular–cuerpo son señales débiles
basadas únicamente en el ID del artículo. La materialización v2 ya genera
pasajes con el procesamiento de producción y tripletes cross-topic, pero no
convierte las anotaciones en etiquetas humanas ni confirma que los negativos
sean realmente irrelevantes. Los pares entre artículos del mismo grupo no
garantizan relevancia en ambos sentidos. No usar estos candidatos para
entrenar.

### Entrenador real, todavía bloqueado

`evaluation/models/train_nemotron.py` implementa el flujo para datos reales y
comparte el checkpoint fijado y las capas entrenables con la prueba sintética.
La validación local, que no carga el modelo ni usa GPU, se ejecuta con:

```bash
python3 -B -m evaluation.models.train_nemotron \
  --inventory evaluation/results/postgres-candidates-100-20261217.json \
  --review evaluation/results/phase1-review-100-20261217-ai-event-review-partitioned-v6.json \
  --pairs evaluation/results/training-triplets-100-20261217-ai-candidate-v2.json \
  --passages evaluation/results/training-passages-100-20261217-v2.json \
  --validate-only
```

El entrenamiento requiere que el archivo se haya actualizado mediante revisión
humana a `status: human_approved`, `training_ready: true`, un
`human_approval_reference` y tripletes `label_status: human_approved`. Además
requiere las confirmaciones explícitas `--confirm-human-approved-labels`,
`--confirm-model-parity` y `--authorize-gpu-training`, un checkpoint local ya
descargado y la activación de pooling verificada. Para un piloto expresamente
autorizado con etiquetas de IA existe la opción separada
`--experimental-ai-labels`; exige `--authorize-gpu-training`,
`--confirm-local-runtime-parity` y una activación de pooling, y conserva el
estado de candidato en el checkpoint y sus métricas. Una comprobación local
no certifica paridad con producción; el checkpoint experimental no está
aprobado para despliegue. La validación actual reporta 124 tripletes, pero el
estado sigue siendo `candidate_only_not_training_ready`.

Se ejecutó una época experimental autorizada con etiquetas de IA y paridad
verificada únicamente en el runtime local. Los pesos parciales y el informe
comparativo de validation están ignorados por Git:

- `evaluation/results/nemotron-100-v6-ai-experimental-20261217.safetensors`
- `evaluation/results/nemotron-100-v6-ai-experimental-20261217-validation.json`

La comparación local no verifica el servicio vLLM de producción, que no
respondió. Validation cubre dos grupos de eventos candidatos y no existe
cohorte prospectiva independiente. Por tanto, ni los tripletes ni el checkpoint
están listos para producción.

## Cuarentena de juicios automáticos

La [auditoría dirigida](phase1-judgment-quarantine.json) identifica positivos
automáticos incorrectos; conserva su procedencia y no los presenta como
etiquetas humanas. Para verificarla frente a la matriz y los Markdown locales:

```bash
python3 -B -m evaluation.dataset.quarantine_judgments
```

Con `--output RUTA_NUEVA.json` se genera una copia separada que reemplaza
esos positivos por `unreviewed`, con el juicio original anidado. Nunca se
sobrescribe la matriz original. Los runners existentes **no consumen esta
copia automáticamente**: rechazan una matriz AI incompleta. No se deben
recalcular Recall o nDCG como si los pares retirados fueran negativos ni
afirmar que los restantes son correctos.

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

Las anotaciones históricas se representan como listas JSON y se validan con
`validate_annotations` en `annotations.py`: `events.json`, `queries.json`,
`approaches.json` y `judgments.json`. Este último se conserva para reproducir
las cuatro consultas anteriores; la evaluación ampliada consume exclusivamente
`judgments-ai.json`.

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

Cada consulta nueva incluye `relevance_rubric` o `expected_answer`, con una
respuesta de referencia o criterios que separan una respuesta directa de una
mención temática. El conjunto ampliado tiene 15 consultas y 15 acontecimientos
independientes: cinco consultas de calibración y diez de evaluación. Las
consultas heredan la partición de su acontecimiento; no se distribuyen
paráfrasis ni consultas del mismo acontecimiento entre las dos particiones.
`validate_query_coverage` comprueba estos mínimos y la presencia de una guía de
relevancia antes de ejecutar el benchmark.

Las consultas se seleccionan a partir de hechos verificables en la instantánea
elegible, procurando una consulta por acontecimiento y variedad de fuentes y
temas. La rúbrica fija la respuesta esperada y los límites del hecho consultado
antes de generar juicios o ejecutar modelos de embeddings. Una pregunta negativa
de control especifica que no hay cobertura del acontecimiento en la
instantánea; no se interpreta la falta de una etiqueta como una respuesta
negativa.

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

## Juez local y matriz AI-only

La nueva matriz `judgments-ai.json` se genera por separado de
`judgments.json`, que conserva las anotaciones históricas. El juez no recibe
resultados ni puntuaciones de embeddings: evalúa cada consulta frente al texto
completo del artículo y su rúbrica. La matriz incluye todas las parejas
consulta-artículo elegibles; las que todavía no se han juzgado quedan como
`unreviewed`, no como negativas.

El juez usa `Qwen/Qwen3-8B-GGUF`, cuantización Q6_K, revisión inmutable
`6cfbfc7d8ab95bf485c79fcc40be60930d5b4c8c` (Apache-2.0), verificada por SHA-256
`cb042ccd76795a8830d6be6bd4165245847cc68e41797b13bd61aed4c2cfbce6`. El runtime
es `llama.cpp` en `aa631e031e8043809cc9e79ad0a1488dcd80c4db`; el servidor local
usa contexto de 32768 tokens, máximo normal de 512 tokens de salida (4096 para
un reintento correctivo), temperatura 0.7, `top_p` 0.8, `top_k` 20, penalización
de presencia 1.5 y semilla 42. El servidor se liga a `127.0.0.1`; el texto de
los artículos no se envía a servicios de inferencia externos. Los pesos y la
caché se guardan fuera del repositorio en `~/.cache/egia-judge/`.

Para descargar y verificar el checkpoint, desde la raíz del repositorio:

```bash
uv run --no-project --with huggingface_hub==0.36.2 \
  python -m evaluation.judge.download
```

Para probar una pareja sin escribir resultados de prueba en el repositorio:

```bash
uv run --with-requirements requirements.txt \
  python -m evaluation.judge.runner --limit 1 \
  --output /tmp/egia-judge-smoke.json \
  --cache /tmp/egia-judge-smoke-cache.jsonl
```

La ejecución completa y su reanudación usan el mismo comando:

```bash
uv run --with-requirements requirements.txt \
  python -m evaluation.judge.runner
```

Cada juicio correcto se añade de forma durable a una caché externa. Si la
inferencia falla, el comando informa el error y conserva una matriz parcial;
al volver a ejecutarlo, reutiliza las decisiones validadas y vuelve a intentar
las parejas pendientes. El estado, número de parejas revisadas y cobertura se
guardan en `judgments-ai.json`. `--limit` procesa solo las primeras parejas de
la matriz y sirve para verificar la configuración, no para declarar completo
el benchmark.

Para que la evidencia sea verificable, el juez selecciona párrafos numerados
del artículo y el programa construye los extractos directamente desde el texto
fuente. Cada extracto se comprueba como subcadena literal antes de guardarlo;
se almacenan hasta tres párrafos de evidencia, con una frase breve de
razonamiento por extracto y para el juicio general. Si la salida no supera la
validación, puede solicitarse una corrección local con un máximo de 4096 tokens.
Un error persistente no se acepta ni se convierte en un juicio negativo. Estas
etiquetas y sus razonamientos son juicios automáticos, no gold humano, y deben
interpretarse considerando la cobertura y las limitaciones del modelo.

La limpieza y fragmentación común se implementan en `preprocessing.py`. Cada
fragmento conserva `article_id`; los límites se comprueban contra todos los
contadores de tokenizador suministrados, incluidos sus prefijos y tokens
especiales configurados por el adaptador.

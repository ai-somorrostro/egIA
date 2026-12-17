# Benchmark local de embeddings

La preparación y el estado del piloto de generación de respuestas se documentan
por separado en [síntesis](../synthesis/README.md). Este runner evalúa embeddings;
no ejecuta el piloto de LLM ni sus jueces.

## Ejecución

Desde la raíz del repositorio, ejecutar explícitamente el modelo seleccionado:

```bash
python3 -m evaluation.benchmark.runner --models nemotron
```

Los pesos locales de Nomic, F2LLM y Harrier se han retirado. No ejecutar el
runner sin `--models`: su valor predeterminado sigue siendo la comparación
histórica de los cuatro candidatos y requiere restaurar esos pesos. Una
ejecución solo con Nemotron no constituye una comparación completa y conserva
ese estado en el informe. La fragmentación sigue necesitando el tokenizador
de Nomic y su entorno, que se mantienen instalados.

Cada modelo se carga en su entorno aislado documentado en
[`../models/README.md`](../models/README.md). Los artículos y las consultas se
leen de la instantánea y de sus archivos fuente locales; el comando comprueba
que los hashes no hayan cambiado. Los juicios se cargan exclusivamente desde
`evaluation/dataset/judgments-ai.json`; el benchmark falla si falta la matriz,
si no cubre todos los pares elegibles o si contiene juicios humanos. La matriz
debe corresponder a la misma instantánea del corpus. No se envía texto a
servicios externos. El servidor de Harrier se inicia ligado a `127.0.0.1:8080`
y se detiene al terminar.
Si el puerto ya está ocupado o un candidato falla, el informe registra el
error, continúa con los otros candidatos y marca la comparación como parcial.

### Similitud Nemotron a 1024 dimensiones

Para evaluar el modelo ya servido en `127.0.0.1:8000`, sin cargar otro modelo
ni escribir en Elasticsearch:

```bash
python3 -m evaluation.benchmark.production_baseline \
  --output evaluation/results/production-1024.json
```

El comando usa el cliente de producción con prefijos `passage:`/`query:`,
truncamiento y normalización a 1024 dimensiones, el limpiador y el chunker
de producción, y similitud coseno exacta con máximo por artículo. Procesa los
fragmentos en lotes pequeños y no sobrescribe resultados existentes. Requiere
el servicio local de embeddings disponible; consulta su uso compartido antes
de ejecutarlo.

Esta es una aproximación offline, **no una evaluación integral de producción**:
parte de los Markdown de la instantánea, no del Parquet de ingesta, y no
reproduce la separación de directos ni las exclusiones de ingesta, Elasticsearch
HNSW, el umbral, el filtro léxico o la diversidad de medios. Sus métricas
utilizan la matriz AI-only y únicamente consultas de evaluación. Tampoco son
directamente comparables con el benchmark histórico, que usa otro chunking,
formato de entrada y 4096 dimensiones.

Para ejecutar un ejemplo corto, limitado a la partición de calibración y a un
subconjunto pequeño de artículos:

```bash
python3 -m evaluation.benchmark.runner \
  --models nemotron \
  --calibration-smoke \
  --output-dir /tmp/egia-embedding-calibration-smoke
```

Esta muestra incluye los positivos revisados y hasta ocho negativos de
calibración. No utiliza juicios de evaluación para seleccionar los artículos,
no mide generalización y no cuenta como comparación completa.

Opciones disponibles:

```bash
python3 -m evaluation.benchmark.runner --help
python3 -m evaluation.benchmark.runner --models nemotron
```

Por defecto, cada ejecución escribe `run.json`, un JSON por modelo y
`report.md` en `evaluation/results/<id-de-ejecución>/`. Los pesos y los
entornos permanecen fuera del repositorio, en `~/.cache/egia-embeddings/`.
Las nuevas ejecuciones son locales y no se versionan por defecto; la ejecución
corregida `20261202T075900Z` se conserva en el repositorio para su análisis.
El corpus necesario para reproducirla no está versionado; consulta
[`../dataset/README.md`](../dataset/README.md#disponibilidad-del-corpus).
`run.json` conserva, por consulta, el texto de consulta, la lista completa por
coseno, los candidatos admitidos antes de ordenar y la lista final; cada
entrada incluye puntuación, ruta fuente y fecha editorial. Distingue métricas
de similitud sin umbral, candidatos admitidos antes de ordenar y resultado
final. También registra la configuración, versiones, precisión, conteos de
tokens, particiones, métricas, procedencia disponible de los juicios, tiempos,
memoria muestreada y errores.

## Método

1. Se limpia el Markdown con `evaluation.dataset.preprocessing.clean_markdown`.
   Los fragmentos comunes se forman con el tokenizador fijado de Nomic y un
   límite de 480 tokens que incluye `search_document:` y tokens especiales.
   Cada adaptador cuenta sus entradas con su propio tokenizador y prefijos
   (Nemotron incluye la plantilla de chat; Harrier usa el endpoint local
   `/tokenize`). Si cualquier entrada supera el límite fijado para el candidato,
   ese candidato falla explícitamente; no se trunca ni se registra como éxito.
2. Cada candidato procesa todos los fragmentos secuencialmente en su runtime
   aislado. La similitud coseno entre vectores normalizados se agrega al nivel
   de artículo con el máximo de sus fragmentos; no se duplican artículos.
3. La puntuación de abstención se calibra una sola vez por modelo con el
   micro-F1 de las parejas `ai_reviewed` en acontecimientos de `calibration`.
   Los pares `unreviewed` no participan. Las etiquetas de `evaluation` no se
   consultan para fijar el umbral, seleccionar candidatos ni ordenar resultados.
   El umbral se aplica inclusivamente (`score >= threshold`). Una calibración
   sin positivos revisados es un error explícito.
4. Las métricas comparativas se calculan solo sobre consultas de `evaluation`;
   las de `calibration`, usadas para fijar el umbral, quedan fuera de los
   agregados de calidad.
5. Se guardan primero todos los artículos por similitud y después los
   candidatos que superan el umbral. La ordenación final sitúa primero el
   artículo con día editorial conocido más reciente; entre los restantes
   favorece menor solapamiento léxico Jaccard con los ya seleccionados. Los
   artículos sin fecha van al final y los empates se resuelven de forma
   determinista por identificador. Se compara el día, no se inventan horas para
   desempatar fechas de precisión distinta.
6. Las métricas se calculan después de generar rankings, separadas por
   `human_reviewed`, `ai_reviewed` y `unreviewed`, antes y después de la
   reordenación. Recall@5/10, MRR y nDCG@10 se promedian macro sobre consultas
   con al menos un relevante juzgado de ese estado. Se informan por separado el
   número de parejas juzgadas, positivos y cobertura; `unreviewed` solo aporta
   cobertura y nunca se trata como negativo.

La presencia y posición del artículo relevante con fecha conocida más reciente,
la cobertura de enfoques y fuentes y las fechas desconocidas se guardan por
consulta y estado de revisión. La diversidad léxica es solo un proxy: no
demuestra que los enfoques editoriales sean distintos. Una abstención solo se
describe como «sin respuesta según la revisión automática» cuando todos los
artículos elegibles de la consulta están revisados automáticamente como no
relevantes; no equivale a una confirmación humana ni objetiva.

## Lectura del informe y limitaciones

- `comparison_complete` solo es verdadero cuando los cuatro modelos terminan
  con éxito y la matriz AI-only está completa. `embedding_comparison_complete`
  indica por separado si terminaron los cuatro modelos. Una matriz parcial deja
  el benchmark en estado `partial` y su cobertura se muestra explícitamente. Un
  fallo de modelo tiene estado `failed`, tipo, mensaje y traceback; sus métricas
  no se sustituyen por valores inventados.
- `similarity_ranked_all` mide la recuperación semántica. La lista
  `retrieved_before_reranking` muestra el efecto del umbral. La lista
  `ranked_after_reranking` mide solo el cambio de orden, no puede recuperar un
  artículo que el umbral haya descartado.
- Las métricas por estado tienen denominadores distintos. En particular,
  `ai_reviewed` es una evaluación de juicios automáticos y no una medición de
  gold humano. La matriz de esta evaluación es AI-only; no contiene ni combina
  las anotaciones históricas humanas.
- El conjunto es pequeño y una muestra automática puede contener errores de
  juicio. La calibración también es pequeña y optimiza F1 en las parejas
  revisadas disponibles; el umbral no es una garantía de ausencia.
- Los tiempos se miden localmente. La memoria y utilización de GPU son máximos
  observados mediante muestreo cada 0,5 segundos, no picos exactos atribuibles
  exclusivamente al proceso.
- Los fallos de modelo se informan como resultados parciales. Los datos
  publicados por las fichas de modelos no se mezclan con mediciones locales.

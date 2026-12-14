# Design

## Context

La motivación y los límites funcionales figuran en `proposal.md`; los requisitos verificables, en `specs/evaluacion-embeddings-noticias/spec.md`. `evaluation/dataset/`, `evaluation/judge/` y `evaluation/results/` no contienen todavía un benchmark. Los artículos son Markdown con metadatos heterogéneos y contenido auxiliar; hay duplicados exactos y algunas fechas editoriales solo aparecen en el cuerpo. Los artículos de G24 incluyen gallego.

La GPU observada es una NVIDIA A800 de 40 GiB. Esto no demuestra que los modelos o sus runtimes funcionen con la memoria disponible en el momento de ejecución.

## Goals / Non-Goals

**Goals:**

- Separar preparación de datos, inferencia, ordenación y cálculo de métricas para identificar qué parte causa cada resultado.
- Mantener las ejecuciones locales, trazables y repetibles, sin depender de un servicio externo de inferencia.
- Medir calidad y coste de los checkpoints concretos, incluida la cuantización de Harrier.

**Non-Goals:**

- Crear una integración productiva del índice, el agente o el scraper.
- Inferir la veracidad, la posición política o la calidad periodística de un artículo a partir de sus embeddings.

## Decisions

### Instantánea y anotación

Construir un manifiesto versionable a partir de los Markdown de `data/`: identificador estable, rutas originales, fuente, hash, texto limpiado y metadatos editoriales. Consolidar únicamente duplicados exactos sin borrar archivos. Registrar las transformaciones y preservar una correspondencia artículo-fragmentos. Los pesos, índices y salidas voluminosas no se incorporan al repositorio.

Excluir de la instantánea evaluable los recortes confirmados como solo vídeo mediante una lista explícita de identificadores de contenido y motivos; conservar los originales disponibles y registrar también la instantánea anterior a las exclusiones. Como excepción aceptada, el recorte de Asensio ya ausente conserva metadatos históricos explícitos: se usan para reconstruir el identificador original y se señala su ausencia, sin afirmar que se hayan vuelto a verificar sus bytes. Si la ruta reaparece con contenido distinto, la generación falla y exige revisión. La revisión de posibles nuevos recortes sin texto es manual: la presencia de vídeo no basta para excluir una noticia con contenido periodístico textual. La procedencia de revisiones ya efectuadas conserva la instantánea original, sin atribuirles una revisión nueva.

Guardar en `evaluation/dataset/` las consultas, particiones por acontecimiento y juicios por artículo, distinguiendo `human_reviewed`, `ai_reviewed` y `unreviewed`. Conservar sin cambios cada propuesta inicial y guardar la revisión final de la IA en un registro `ai_review` separado, con relevancia, enfoques, evidencia del texto completo, razonamiento e identidad explícita del revisor. La procedencia de la revisión se conserva aparte de la procedencia de la propuesta e incluye asistente, versión del modelo (o que no está expuesta), versión y hash de la instrucción e instantánea. Los resultados de IA no se escriben en `human_review` ni se presentan como etiquetas gold humanas; los diez juicios ya revisados por personas conservan su origen.

El revisor de IA debe examinar el artículo fuente completo para cada pareja consulta-artículo, no solo el título o el extracto de la propuesta. No puede usar salidas ni puntuaciones de los cuatro modelos candidatos. Incluir preguntas amplias y específicas, reformulaciones, referencias a personas, lugares y fechas, negativos difíciles de acontecimientos similares, consultas sin respuesta y casos español-gallego cuando el corpus lo permita. Un artículo puede tener varios enfoques. Los pares sin revisión completa permanecen `unreviewed`; informar la cobertura y el método de revisión en las métricas. Solo identificar una consulta como «sin respuesta según la revisión automática» cuando todos sus pares de la instantánea evaluable estén `ai_reviewed` como no relevantes; no presentarla como ausencia confirmada por una persona.

Separar acontecimientos entre calibración y evaluación para evitar fuga entre cobertura del mismo evento. Los ejemplos y el tamaño efectivo dependen del corpus revisado; informar de su distribución y limitaciones, sin presentar una muestra pequeña como representativa ni mezclar silenciosamente resultados humanos y automáticos.

### Fechas y contenido

Extraer actualización editorial y publicación del front matter o del cuerpo cuando la fuente lo indique explícitamente. Conservar valor original, valor normalizado, precisión, zona horaria cuando conste y procedencia. No confundir `created` con fecha editorial. Si no se puede interpretar una fecha con confianza, marcarla como desconocida para revisión; no adivinar.

Limpiar los elementos no periodísticos identificables sin perder titular ni contenido relevante. Determinar fragmentos comunes a todos los candidatos y comprobarlos con cada tokenizador, contando prefijos y tokens especiales; registrar límites, solapamiento y cualquier texto excluido. Agregar el máximo de similitud de los fragmentos de un artículo, evitando duplicar artículos en la lista. Esta opción favorece comparabilidad; como contrapartida, no explota al máximo los contextos largos. Una evaluación de texto completo por modelo sería complementaria, no el resultado principal.

### Modelos y entornos

Fijar revisiones de los modelos y versiones efectivamente probadas de paquetes y runtimes en el manifiesto de ejecución:

| Candidato | Checkpoint | Tratamiento |
| --- | --- | --- |
| Nomic | `nomic-ai/nomic-embed-text-v2-moe` | Prefijos `search_query:` y `search_document:`; límite de 512 tokens; revisar código remoto antes de permitir `trust_remote_code`. |
| Nemotron | `nvidia/Nemotron-3.5-Embed-8B-BF16` | Prefijos y procesamiento de la ficha; modelo multimodal evaluado únicamente con texto. |
| F2LLM | `codefuse-ai/F2LLM-v2-8B` | Instrucción de consulta y documentos sin prefijo, según la ficha. |
| Harrier | `IntezraInc/harrier-oss-v1-27b-GGUF`, archivo `harrier-27b-Q6_K.gguf` | `llama.cpp` con pooling del último token, normalización e instrucción de consulta; cuantización comunitaria corregida. |

Preparar entornos aislados y reproducibles según las fichas: PyTorch/Transformers/Sentence Transformers para los modelos compatibles, vLLM cuando el modelo y hardware lo soporten, y `llama.cpp` con CUDA para Harrier. No asumir que vLLM sirve GGUF o que todos los modelos comparten el mismo runtime. Comprobar licencia, descarga, suma de comprobación, versiones y una inferencia de humo por candidato; fijar dependencias después de comprobar compatibilidad. Documentar la instalación y la ubicación de caché sin incluir pesos ni credenciales en git. Cada modelo usa un índice independiente.

### Recuperación y ordenación

Normalizar vectores y ordenar por coseno, agregando por artículo. Aplicar una política común y documentada de selección de candidatos y abstención; calibrar sus parámetros solo en la partición de calibración, sin usar relevancia ni etiquetas del conjunto de evaluación durante la inferencia. Si la calibración es insuficiente, declarar la limitación en vez de decidir que siempre existe una coincidencia. Registrar todos los candidatos y sus puntuaciones.

Sobre los candidatos admitidos, seleccionar primero la fecha editorial más reciente conocida y después favorecer enfoques distintos con una regla determinista común de diversidad textual, sin usar etiquetas de revisión; mantener artículos sin fecha conocida al final. Las etiquetas humanas y automáticas se reservan para medir diversidad, no para ayudar al ranker. La diversidad textual es una aproximación y no garantiza que los enfoques identificados por personas o por IA sean distintos. En empates de fecha o precisión insuficiente usar identificador estable, sin inventar horas.

La ordenación solo puede elegir entre lo recuperado: evaluar explícitamente si el artículo relevante más reciente estaba en los candidatos, además de si aparece primero en la salida. Los resultados sin fecha no justifican afirmar que un artículo fechado es el más reciente del corpus.

### Métricas e informe

Informar por consulta y modelo de Recall@5 y Recall@10, MRR y nDCG@10 para las consultas con relevantes juzgados; especificar la definición de relevancia y tratamiento de empates. Medir por separado la detección de ausencia para consultas sin respuesta, la presencia y posición del artículo relevante más reciente de fecha conocida, y la cobertura de enfoques y fuentes en los primeros resultados frente a los disponibles en los juicios. Informar de casos sin fecha, juicios incompletos y denominadores para cada métrica.

Registrar hardware, memoria disponible, pico de VRAM, tiempo de carga, latencia de consulta y velocidad de indexación, tamaño y precisión de vectores, número de fragmentos, parámetros, versiones y errores. Ejecutar modelos secuencialmente con las mismas condiciones de corpus y documentar diferencias de runtime, precisión, lotes y calentamiento. No comparar cifras de tarjetas de modelo como si fueran mediciones locales. Mostrar resultados por idioma y tipo de consulta cuando la muestra permita interpretarlos; informar de tamaños.

## Risks / Trade-offs

- [Corpus y juicios pequeños o concentrados] → informar de tamaños, distribución, cobertura y errores por consulta; ampliar la instantánea y repetir cuando haya más variedad.
- [Fechas ausentes, ambiguas o solo al nivel de día] → conservar procedencia y precisión, revisar manualmente y no usar fecha de captura como sustituto.
- [La similitud temática confunde acontecimientos o no detecta ausencia] → incluir negativos difíciles y consultas sin respuesta; calibrar separadamente y reportar errores.
- [La diversidad automática confunde fuente con enfoque] → usar etiquetas humanas independientes para medirla y documentar los límites de la señal de selección.
- [El revisor de IA asigna relevancia o enfoques incorrectos] → conservar evidencia y procedencia, distinguir juicios automáticos de humanos y reportar las métricas como AI-reviewed, no como verdad de referencia humana.
- [Runtimes, licencias, memoria y precisión difieren] → aislar versiones, revisar licencias y ejecutar pruebas de humo; si falla un candidato, informar sin ocultar el fallo.
- [Código remoto o modelos de terceros] → revisar antes de ejecutar, fijar revisión y no enviar artículos ni datos locales a servicios externos.

## Migration Plan

No hay migración de producción. Preparar entornos y cachés aislados, crear y revisar la instantánea y las anotaciones, validar los adaptadores y ejecutar los modelos secuencialmente; guardar manifiestos e informes. Para deshacer una ejecución, conservar las fuentes y retirar únicamente sus resultados y cachés previa autorización, sin modificar los artículos originales.

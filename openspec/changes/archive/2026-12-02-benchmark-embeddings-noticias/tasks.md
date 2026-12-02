# Tasks

## 1. Corpus y fechas

- [x] 1.1 Definir el formato del manifiesto de instantánea y generar identificadores, hashes, fuentes y rutas; verificar reproducibilidad y consolidación de duplicados exactos sin modificar los originales.
- [x] 1.2 Extraer y normalizar fechas editoriales con valor original, precisión y procedencia; probar actualización, publicación, formatos distintos, fechas ambiguas y ausencia sin usar `created`.
- [x] 1.3 Preparar la limpieza de Markdown y fragmentación común, con trazabilidad artículo-fragmento; probar conservación del contenido, límites de tokenizadores y agregación sin artículos duplicados.
- [x] 1.4 Documentar la creación de la instantánea, tratamiento de fechas y revisión de incidencias; comprobar los ejemplos con el corpus del repositorio.

## 2. Conjunto de referencia

- [x] 2.1 Actualizar el formato y la validación para distinguir `human_reviewed`, `ai_reviewed` y `unreviewed`, conservar la procedencia de la revisión y probar conversiones válidas, referencias erróneas y que ningún estado se confunda con otro.
- [x] 2.2 Elaborar y revisar un conjunto gold con preguntas, eventos, enfoques y negativos difíciles a partir de la instantánea; entregar los juicios y un resumen verificable de cobertura y distribución.
- [x] 2.3 Excluir de forma reproducible los recortes confirmados como solo vídeo de la instantánea evaluable y sus parejas; conservar los originales disponibles y la procedencia de revisiones previas, y documentar la excepción aceptada para el recorte de Asensio ausente con sus metadatos históricos. Revisar con IA el texto completo de cada pareja de las dos consultas nuevas con artículos elegibles; registrar por pareja relevancia, enfoques, evidencia, razonamiento y procedencia separada de la propuesta; actualizar juicios y resumen; comprobar cobertura y permitir llamar a la Copa «sin respuesta según la revisión automática» solo si todos sus pares elegibles son `ai_reviewed` no relevantes.
- [x] 2.4 Separar calibración y evaluación por acontecimiento; verificar que no comparten acontecimientos y documentar el proceso de revisión y las limitaciones del conjunto.

## 3. Entornos y candidatos

- [x] 3.1 Revisar licencias, requisitos y procedencia de los cuatro checkpoints; documentar versiones, descarga verificada, cachés y recursos sin incluir pesos ni secretos en git.
- [x] 3.2 Preparar entornos aislados con dependencias compatibles, incluido vLLM cuando corresponda y `llama.cpp` con CUDA para Harrier; verificar instalaciones y registrar versiones reales.
- [x] 3.3 Preparar Nomic y comprobar con inferencia local los prefijos, el límite de entrada y vectores normalizados; revisar y fijar el código remoto antes de ejecutarlo.
- [x] 3.4 Preparar Nemotron y F2LLM y comprobar con inferencia local el formato específico de consulta y documento, dimensiones y normalización de cada uno.
- [x] 3.5 Preparar el Harrier Q6_K corregido y comprobar con inferencia local la carga GGUF, pooling, dimensiones, normalización y uso de memoria en la A800.
- [x] 3.6 Documentar comandos de instalación e inferencia de humo por candidato; verificar que se pueden reproducir y que los fallos quedan registrados explícitamente.

## 4. Recuperación y ordenación

- [x] 4.1 Implementar adaptadores por modelo y ejecución secuencial sobre los fragmentos comunes; probar prefijos, agregación por artículo y registro de versión, precisión y errores.
- [x] 4.2 Implementar búsqueda coseno y calibración de candidatos y abstención usando solo la partición de calibración; probar consultas sin coincidencias y aislamiento de las etiquetas de evaluación.
- [x] 4.3 Implementar la ordenación común: primero fecha editorial conocida más reciente, después diversidad textual y finalmente artículos sin fecha; probar empates, fechas imprecisas y diversidad sin usar etiquetas gold.
- [x] 4.4 Documentar parámetros, criterios de selección y limitaciones de la ordenación; verificar que las listas previa y posterior se guardan por consulta.

## 5. Evaluación y resultados

- [x] 5.1 Calcular Recall@5, Recall@10, MRR y nDCG@10 con denominadores y cobertura separada para juicios `human_reviewed`, `ai_reviewed` y `unreviewed`; validar con ejemplos de rankings conocidos y juicios incompletos.
- [x] 5.2 Evaluar abstención, recuperación y posición del artículo relevante más reciente, cobertura de enfoques y fuentes, y fechas desconocidas; identificar como resultado de IA la abstención sobre una consulta clasificada por IA como sin respuesta, y probar ausencia de resultados y pérdida del artículo reciente.
- [x] 5.3 Medir carga, indexación, latencia, memoria y configuración por modelo; comprobar que las mediciones y fallos se distinguen de datos publicados.
- [x] 5.4 Generar un informe reproducible por modelo y consulta, con particiones, versiones, método y procedencia de revisión, limitaciones y resultados parciales explícitos; identificar los juicios de IA como tales y no como gold humano, y verificar su correspondencia con los datos de ejecución.
- [x] 5.5 Documentar la ejecución y lectura de métricas; comprobar los comandos documentados con una ejecución pequeña de prueba.

## 6. Validación integral

- [x] 6.1 Ejecutar las pruebas relevantes de corpus, anotaciones, recuperación, ordenación y métricas; verificar que cubren los escenarios de la especificación.
- [x] 6.2 Ejecutar el benchmark sobre la instantánea revisada y los candidatos disponibles; comprobar que el informe identifica modelos fallidos y no declara completa una comparación parcial.

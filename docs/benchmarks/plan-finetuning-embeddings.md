# Plan de preparación y fine-tuning de embeddings

## Estado y límites

El objetivo es mejorar la recuperación de noticias sin empeorar la búsqueda
existente. **No se ha entrenado un modelo con noticias ni hay pares aprobados
para entrenamiento.** El usuario confirmó en esta sesión que todas las fuentes
de la muestra de 100 están autorizadas para entrenamiento y evaluación; la
declaración se registró en una copia separada del registro, sin verificación
jurídica independiente. Hay agrupaciones propuestas por el asistente, pero la
revisión de eventos y particiones sigue incompleta y no hay pares aprobados.
La GPU y la revisión exacta del modelo servido tampoco están confirmadas.

El [informe de fuentes](../informe-limitaciones-legales-fuentes.md) distingue
restricciones y posibles condiciones por medio. Una licencia no comercial no
acredita por sí sola derechos sobre contenido de terceros; registrar la
resolución aplicable por artículo y uso, con un responsable y fecha. No
convertir ese informe orientativo en autorización automática.

## Diagnóstico realizado

El 17 de diciembre de 2026 a las 11:03:58 +01, una consulta de solo lectura y
en una transacción de instantánea contabilizó 12.554 filas actuales en
PostgreSQL. Había 13 sin fecha de publicación, 226 con publicación posterior a
la captura, 113 con modificación posterior a la captura y tres publicaciones
posteriores al momento de consulta. Son señales para investigar, no prueba de
que cada registro sea incorrecto. Hay 11.864 artículos con idioma registrado
`es`, 650 `gl`, 22 `eu` y 18 `ca`; no se ha verificado el idioma real.
Los registros cambian con la ingesta y los conteos no identifican eventos.

El perfilador solo consulta agregados y fechas, sin extraer titulares ni
cuerpos. Se puede repetir desde este entorno, usando la configuración ya
disponible en el scheduler, sin imprimir credenciales:

```bash
sudo -A docker exec -i egia-ingest-pipeline-scheduler-1 \
  python -B - < evaluation/dataset/postgres_profile.py
```

La conexión establece transacción `REPEATABLE READ READ ONLY` y timeout; el
resultado es un diagnóstico de las filas actuales, no un snapshot reproducible
de su contenido. El contenedor usa una copia del proyecto distinta a esta
sesión, por eso el script se suministra por stdin. No guardar la salida en una
ruta existente ni publicar datos que no deban compartirse.

### Preparación de la muestra de 100

Existe una muestra local de 100 referencias de PostgreSQL, sin texto ni
etiquetas, en `evaluation/results/postgres-candidates-100-20261217.json`.
Su selección y recreación están documentadas en el
[README del dataset](../../evaluation/dataset/README.md#muestra-de-100-artículos).
El inventario y el registro de revisión están ignorados por Git. En una
comprobación de solo lectura a las 10:24 UTC del 17 de diciembre se encontraron
las 100 filas sin cambios en su contenido ni metadatos registrados; esto no
garantiza que sigan iguales más adelante.

Tras una nueva consulta de solo lectura a PostgreSQL, los 100 registros
seleccionados seguían presentes y sin cambios de metadatos o hashes. Se creó
`evaluation/results/phase1-review-100-20261217-rights-confirmed.json` como
copia del registro original, guardando la confirmación del usuario para train
y evaluación; el archivo original permanece intacto. También se generó
`evaluation/results/phase1-event-review-packet-100-20261217.json` con titular,
URL y metadatos, sin cuerpos, para revisión humana. Esto no asigna eventos ni
particiones y no convierte los candidatos en pares.

Por petición del usuario, se revisaron los titulares y leads disponibles de
los 92 artículos pendientes. La clasificación v3 está en
`evaluation/results/event-annotations-100-20261217-ai-review-v3.json` y
`evaluation/results/phase1-review-100-20261217-ai-event-review-v3.json`: 6
grupos candidatos (21 artículos), 68 singleton provisionales y 11 exclusiones
de supervisión por eventos. El generador produce 68 pares positivos y 3
negativos candidatos en
`evaluation/results/event-pair-candidates-100-20261217-ai-review-v3.json`.
Son anotaciones asistidas por IA, no etiquetas humanas; los singleton solo
indican que no se encontró una coincidencia clara dentro de esta muestra y no
deben usarse como negativos.

La partición v6 asigna 53 artículos a train, 18 a validation, 18 a test y 11 a
exclusión. Es una aproximación 60/20/20 sobre los 89 elegibles; cada grupo
candidato queda en una única partición. El chequeo de metadatos pasa, pero
los eventos relacionados y los duplicados aproximados requieren revisión.
El test es retrospectivo y ya fue visto durante la preparación anterior: no es
ciego ni sustituye un test prospectivo independiente.

Se materializaron en modo de solo lectura y tras cotejar los hashes 176 pasajes
para los 71 artículos de train y validation. El pipeline produjo 124 tripletes
candidatos (96 train, 28 validation), con referencias a pasajes de producción.
Los artículos de test no se incluyeron en estos archivos de entrenamiento.
Las anotaciones siguen siendo asistidas por IA, no etiquetas humanas; los
distractores de otros temas pueden ser demasiado fáciles. Los artefactos se
guardan localmente con permisos restrictivos y no se versionan.

[`train_nemotron.py`](../../evaluation/models/train_nemotron.py) ya valida
datos reales y contiene el ciclo de ajuste. El flujo ordinario requiere dataset
marcado como `human_approved`, aprobación humana, paridad de inferencia
confirmada y autorización explícita de GPU. El usuario autorizó además un
piloto experimental con etiquetas de IA, sujeto a comprobar la paridad del
runtime local; ese piloto no convierte las etiquetas en humanas ni demuestra
paridad con el servicio de producción. La ejecución `--validate-only` confirmó los 124
tripletes y 248 referencias de pasaje sin cargar el modelo ni usar GPU.

Con autorización explícita posterior se ejecutó una época experimental con los
96 tripletes candidatos de train. El checkpoint guarda solo las dos matrices
ajustadas, no un modelo completo ni un adaptador LoRA, en
`evaluation/results/nemotron-100-v6-ai-experimental-20261217.safetensors`.
Se verificó su carga. Sobre 28 tripletes candidatos de validation, la pérdida
contrastiva pasó de 0,310735 en el modelo base a 0,286235 en el ajustado; los
positivos superaron a los negativos en 25 y 26 casos, respectivamente. Son dos
eventos candidatos con negativos fáciles y etiquetas de IA: no demuestran una
mejora de recuperación general. No se usó test.

La comparación local con tres textos sintéticos y el checkpoint fijado dio
similitudes coseno entre 0,999950 y 0,999966 entre vLLM y Transformers con
pooling medio y activación identidad. No verifica el servicio de producción,
que no respondió, ni sustituye la revisión humana. Tampoco existe una cohorte
prospectiva de test; validation solo contiene dos grupos con pares positivos.

Se conserva `evaluation/results/phase1-review-100-20261217.json`, el registro
original con las 100 asignaciones, derechos y eventos pendientes. Las herramientas de
[comprobación](../../evaluation/dataset/README.md#preparación-y-comprobación-de-la-muestra)
permiten detectar cambios, ausencias, permisos sin documentar y eventos o
cuerpos idénticos entre train y validación. No verifican los documentos legales
ni detectan todas las relaciones semánticas. Se han preparado
[candidatos locales de eventos y pares](../../evaluation/dataset/README.md#candidatos-locales-de-eventos-y-pares),
todavía sin revisión humana. Las anotaciones no acreditan que los artículos
singleton sean eventos realmente únicos fuera de la muestra. Aún no existen
pares aprobados, test independiente ni validación de paridad con el modelo
servido; el entrenador real está bloqueado por esas puertas.

Una consulta sin carga de trabajo a la GPU del host indicó una NVIDIA A800 de
40.960 MiB con 40.441 MiB libres en ese momento; no confirma disponibilidad
reservada ni memoria suficiente para entrenar. El endpoint local de embeddings
no respondió en la comprobación de ese momento. No se cargó ningún modelo.

Con autorización posterior para una prueba breve en GPU y solo textos
sintéticos, se ejecutó
[`train_nemotron_synthetic.py`](../../evaluation/models/train_nemotron_synthetic.py)
con el checkpoint local fijado `781e779ee4ca9c2d2a4f38321993556baeab49a1`.
Un paso contrastivo a 1024 dimensiones verificó gradientes finitos, cambios en
dos matrices del último bloque textual y el guardado y lectura del checkpoint
sintético. El máximo de memoria GPU asignada comunicado por PyTorch fue
16.202 MiB; al finalizar la GPU quedó libre. Transformers mostró el aviso
`Unrecognized keys in rope_parameters: apply_yarn_scaling`; investigar la
compatibilidad antes de una comparación real. El resultado no demuestra
paridad con el servicio, mejora de calidad ni capacidad para un entrenamiento
completo. El script está limitado a textos sintéticos y **no es aún un
entrenador de producción con el dataset de PostgreSQL**.

La ejecución registrada usó `AutoProcessor.apply_chat_template`, mientras que
el cliente de producción usa el formato de `EmbeddingConfig` (por defecto,
prefijos `query:`/`passage:`). El smoke sintético ahora toma el formato del
cliente y lo guarda en los metadatos del checkpoint; este cambio todavía no se
ha ejecutado en GPU. La paridad de pooling, activación y revisión servida sigue
sin demostrar. No iniciar otra carga de modelo hasta tener una ventana de GPU
aprobada.

## Fase 0: derechos, corpus y calidad

1. **Autorizar y acotar.** Documentar por fuente y artículo los derechos para
   conservar, evaluar y entrenar, incluidas agencias y terceros; excluir lo
   dudoso. Acordar acceso interno, plazo de conservación y borrado con el
   responsable. Confirmar licencia y revisión del modelo por separado.
2. **Congelar versiones autorizadas.** Tras la aprobación, construir un
   snapshot inmutable de artículos elegibles: ID, fuente, URL normalizada,
   hash del contenido utilizado, fechas de publicación, modificación,
   captura y observación, idioma, sección y versión del limpiador. Conservar
   copias solo si la autorización lo permite; si no se pueden conservar,
   registrar que la comparación no será totalmente reproducible. El
   [upsert de PostgreSQL](../../storage/postgres/db.py#L357) sobrescribe
   campos: una fecha antigua no demuestra que esa versión existiera entonces.
3. **Cuarentena.** Revisar fechas ausentes, futuras o posteriores a captura,
   directos, texto ajeno al artículo, boilerplate, paywalls y registros cortos.
   No corregir automáticamente ni asumir que la fecha de captura demuestra
   que cada fragmento estuviera disponible en la fecha editorial.
4. **Eventos y duplicados.** Detectar candidatos con URL, hash, títulos y
   proximidad temporal; comprobar similitud y relaciones entre noticias del
   mismo evento. Conservar razones y evidencia de cada agrupación; una señal
   automática o ausencia de coincidencias no garantiza independencia.
   Mantener los casos inciertos en cuarentena.

**Salida:** inventario autorizado y snapshot verificable, informe de
incidencias y grupos de eventos revisados. No se ha producido todavía.

## Fase 0b: evaluación independiente

1. Fijar antes de construir ejemplos un conjunto de eventos de validación y un
   **test prospectivo** de eventos posteriores, que no aparezcan en train ni en
   el benchmark observado. El corte se decidirá cuando haya permisos y datos;
   los candidatos históricos existentes no son un test intacto.
2. Mantener cada evento y sus duplicados en una sola partición. Apartar o
   revisar noticias que enlacen eventos entre particiones; comprobar también
   nombres alternativos y noticias de seguimiento. No dividir chunks del mismo
   artículo. Reservar test sin usarlo para minería, selección ni calibración.
3. Congelar el corpus disponible y su hash para cada ejecución. Si se afirma
   una evaluación histórica, demostrar la disponibilidad de **cada versión**
   en la fecha de la consulta. Si esto no es posible, evaluar prospectivamente
   desde la fecha de congelación, sin fingir reconstrucción histórica.
   El corpus de búsqueda puede incluir distractores anteriores autorizados;
   separarlo de las particiones usadas para entrenar.
4. Propuesta inicial, a acordar según eventos disponibles: 20–30 consultas por
   partición de evaluación, repartidas por tema, medio, idioma y dificultad.
   No es un mínimo estadístico validado. Incluir consultas sin respuesta,
   distinción mismo tema/distinto evento y, cuando proceda, búsqueda cruzada
   español–gallego. Los casos sin respuesta se evalúan por separado.
5. Reducir el trabajo humano mediante juicio local con citas literales y
   revisión de una muestra estratificada de acuerdos, desacuerdos, primeros
   resultados y no recuperados. Incluir una muestra aleatoria, registrar su
   método y validar que cada cita pertenece al documento; priorizar decisiones
   dudosas. No considerar `unreviewed` como negativo ni calificar como humano
   lo producido por el asistente. Ampliar la muestra si el juez falla; no hay
   un número mágico de revisiones que garantice calidad.
6. La [línea base anterior](embeddings-production-1024-20261216.md) es offline,
   AI-only y contiene errores demostrados. No sirve como umbral gold. Ejecutar
   base y candidato sobre el mismo corpus congelado, consultas y juicios nuevos.
   Con pool incompleto, informar cobertura y métricas sobre juzgados; no
   interpretar recall o nDCG como completos. Medir cobertura/abstención para
   consultas sin respuesta y distribución por evento, idioma y medio.

**Salida:** validación y test congelados, procedencia de cada juicio, informe
de acuerdo e incertidumbre. No confundir solapamiento entre consultas y corpus
de búsqueda con solapamiento de eventos entre entrenamiento y test.

## Fase 1: datos y entrenamiento propuesto

1. **Pares:** generar solo desde train autorizado; consulta–pasaje respaldado
   por evidencia del mismo evento. Un titular–cuerpo puede ser señal débil,
   no gold: eliminar la copia literal del titular del texto usado como objetivo
   para evitar que la tarea se reduzca a una coincidencia. El
   [chunker de producción](../../rag/chunking.py) añade el titular al
   `embedding_text`: debe evaluarse este atajo explícitamente, sin cambiar
   silenciosamente la representación de la línea base.
2. **Negativos:** seleccionar artículos del mismo tema pero otro evento y
   revisar posibles falsos negativos; no usar como negativo un evento
   desconocido o relacionado. Controlar también duplicados y positivos de
   otros ejemplos dentro del mismo batch. Ningún ejemplo procede de test.
   Guardar IDs y hashes, fuente, evento, fecha, juicio, evidencia, procedencia
   y versión de limpieza; no almacenar texto adicional sin autorización.
3. **Modelo:** priorizar la misma revisión de
   `nvidia/Nemotron-3.5-Embed-8B-BF16` que producción, si se identifica.
   La [ficha de NVIDIA](https://huggingface.co/nvidia/Nemotron-3.5-Embed-8B-BF16)
   documenta 4096 dimensiones, truncamiento y renormalización a 1024, y
   prefiere la plantilla de chat con `query:`/`passage:`. También indica que
   la rama textual se inicializó desde Nemotron-3-Embed-8B y permaneció
   congelada en el entrenamiento multimodal. Eso no demuestra que ajustar
   solo el componente textual de otro checkpoint reproduzca producción:
   comprobar revisiones, salida y compatibilidad antes de elegirlo.
4. **Paridad primero:** comparar tokenización, plantilla efectiva, prefijos,
   pooling, truncamiento y normalización de un candidato sin ajustar con el
   servicio real; usar entradas autorizadas o sintéticas. La configuración
   local usa [prefijos simples](../../rag/embeddings.py#L90): no asumir que
   coincide con la plantilla de la ficha sin verificar el runtime. Si no hay
   paridad, resolverla antes de atribuir diferencias al fine-tuning.
5. **Propuesta experimental, no validada:** contrastiva tipo
   MultipleNegativesRankingLoss con negativos filtrados; evaluar pérdida sobre
   las primeras 1024 dimensiones y normalización L2, manteniendo el output
   compatible con producción. Considerar LoRA y BF16 solo si el modelo,
   biblioteca y GPU los soportan. Determinar batch, acumulación, tasa y épocas
   mediante validación; registrar seed, parámetros y revisiones. Falta un
   entrenador verificado para pares reales y su estimación real de memoria.
6. Reservar una ventana de GPU y aprobar presupuesto antes de descargar,
   cargar pesos o entrenar. Hacer smoke test con datos sintéticos, verificar
   gradientes y guardado/carga y después un piloto autorizado. No usar test
   para decidir checkpoint.

## Evaluación y decisión de despliegue

- Medir Recall@5/10, MRR y nDCG@10 cuando los juicios permitan interpretarlos;
  además reportar calidad por consulta/evento, cobertura de juicios,
  incertidumbre por evento, latencia, memoria y coste. Comparar contra el
  mismo modelo base a 1024 y con idénticos datos y procesamiento.
- Propuesta para acordar **antes de mirar test**: mejora absoluta de nDCG@10
  de al menos 0,02 en validación y ninguna pérdida superior a 0,02 en Recall@10,
  con análisis de incertidumbre y sin regresiones críticas por idioma o medio.
  Son objetivos iniciales, no garantías ni resultados. Confirmar con el
  responsable y ajustar al tamaño y calidad reales del test.
- Si pasa las puertas legales, técnicas y de calidad, planificar embeddings de
  artículos y consultas del mismo checkpoint en un **índice nuevo versionado**.
  Reindexar, comparar recuperación real de extremo a extremo, medir coste,
  preparar rollback y cambiar tráfico solo con aprobación. Nunca mezclar
  vectores de modelos distintos en el mismo espacio por compartir dimensión.

## Orden inmediato

1. Resolver permisos de las fuentes y confirmar la revisión del modelo.
2. Preparar un snapshot autorizado e investigar las anomalías temporales.
3. Congelar eventos y evaluación independiente; después construir pares y
   ejecutar el piloto bajo una ventana de GPU autorizada.

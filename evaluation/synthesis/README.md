# Benchmark de síntesis: preparación y piloto ejecutado

Este módulo prepara evidencia controlada para la comparación descrita en
[el cambio OpenSpec](../../openspec/changes/benchmark-sintesis-respuestas/proposal.md).
Conserva los datos, la preparación de modelos y referencias y los componentes
compartidos utilizados por el piloto. La ejecución final se hizo mediante
scripts auxiliares de sesión con Docker/vLLM, no mediante un runner integrado
en este módulo. El piloto terminó, pero no completa el protocolo OpenSpec ni
valida un modelo para producción.

## Piloto final y ubicación de la evidencia

La comparación ampliada de SmolLM2-360M BF16 y Qwen2.5-1.5B Q6_K GGUF usó
44 casos controlados: los 24 originales de este conjunto y 20 variantes
emparejadas con contexto vacío. Conservó las particiones por acontecimiento:
16 casos de calibración y 28 de evaluación. Las variantes no son observaciones
independientes y sus referencias derivadas no tienen revisión independiente.

Ambos candidatos generaron respuestas para todos los casos, con temperatura
cero, semilla 42, contexto máximo de 8192 tokens y reserva de salida de 512.
En evaluación, SmolLM2 alcanzó el límite de salida en 6 respuestas y Qwen en
ninguna. Los dos funcionaron secuencialmente con utilización GPU de 0.4 mientras
el servicio de embeddings seguía activo y sano. Esto comprueba esa coexistencia
con una petición a la vez, no una prueba de carga ni un despliegue validado.

Gemma se usó como juez provisional. El intento estructurado produjo solo
3 controles válidos de 10; el simplificado produjo formato válido para todos,
pero coincidió en todos los campos evaluados en solo 5. No se publican sus
tasas de alucinación, abstención o soporte como métricas fiables. La inspección
de respuestas favorece seguir investigando Qwen, pero detectó errores graves
de atribución y lectura; no hay un ganador certificado para producción.

Los artefactos siguen **fuera del repositorio**, en esta ruta local de la
sesión de ejecución:

```text
/home/anderg1/.copilot/session-state/67c959da-f9f4-4eb8-9564-d558c6118618/files/
```

- `prepare_extended.py` y `extended_contexts.json`: congelación de casos y
  variantes; el hash del conjunto original coincide con el conjunto actual.
- `extended_generate.py`: generación final con Docker/vLLM. Importa utilidades
  de `run_candidates.py` y utiliza `tokenizer_manifest.json`, su caché externa
  y [models.json](models.json).
- `extended_judge.py` y `extended_simple_judge.py`: intentos de juicio y
  diagnósticos de controles, sin certificación.
- `extended-run-20261207a/`: informe `informe.md`, protocolo `protocol.json`,
  respuestas y logs de ambos modelos e intentos de juicio.
- `informe-benchmark.md` y `benchmark_contexts.json`: comparación anterior
  con recuperación real. No mezclar sus contextos ni sus métricas con el
  piloto ampliado.

La comparación anterior también probó Granite, que no tuvo memoria para caché
KV con utilización de 0.4, y Bolt, bloqueado por incompatibilidad del plugin
GGUF de vLLM; ese fallo no demuestra falta de memoria de Bolt. Sus inferencias
mínimas con otros runtimes no demuestran compatibilidad con vLLM.

Estas rutas son locales, no portables ni entregables versionados. Un clon no
incluye los scripts ni los resultados finales. Incorporarlos con sus
dependencias y procedencia sigue pendiente antes de publicar una reproducción
autocontenida. Las nuevas carpetas bajo [results/](../results/) están ignoradas
por defecto; la documentación y los datos de preparación no sustituyen esos
artefactos.

## Contrato y aislamiento

[contracts.py](contracts.py) define acontecimientos, particiones, casos, pasajes,
referencias y protocolo. Un acontecimiento conserva su partición en todas sus
variantes y pistas. El protocolo exige hashes de datos, modelos, instrucciones
y calibración; no admite congelar un conjunto incompleto.

[cases.json](../dataset/synthesis/cases.json) conserva preguntas, contextos
ordenados y procedencia. [references.json](../dataset/synthesis/references.json)
guarda los hechos esperados, su soporte, respondibilidad y revisión por
separado; incluye el hash del archivo de casos para impedir emparejamientos
obsoletos. `candidate_payload` construye exclusivamente pregunta y pasajes del
caso: no entrega referencias ni pasajes de otros contextos.

Los identificadores y hashes se comprueban al cargar los archivos. El validador
también contrasta cada pasaje con el artículo local y sus offsets exactos en el
texto limpio. Que un identificador de soporte exista no demuestra por sí solo
que el texto implique semánticamente el hecho: hace falta revisar la referencia.

## Evidencia controlada

[seeds.json](../dataset/synthesis/seeds.json) contiene selectores de párrafos y
referencias preliminares, preparados sin respuestas candidatas. La preparación
reutiliza las preguntas originales y sus particiones; no lee sus rúbricas de
relevancia como referencias de síntesis.

- **Suficiente:** pasajes que aportan la información solicitada.
- **Parcial:** retirar soporte de parte de la pregunta y marcar esos hechos
  como no respondibles, conservando su procedencia fuera del contexto.
- **Irrelevante:** aportar texto de otro acontecimiento, sin hechos respondibles.
- **Ausente:** contexto vacío, sin completar desde conocimiento externo.
- **Contradictoria:** versiones realmente contrapuestas presentes en las
  noticias, que deben atribuirse sin resolver la controversia.
- **Multifuente:** preguntas que identifican la información aportada por medios
  distintos.

No se alteran noticias ni se inventan contradicciones. El selector exige un
párrafo inequívoco; cuando hace falta contexto anafórico, conserva un intervalo
contiguo hasta otro párrafo identificado. Los offsets y hashes se calculan sobre
la limpieza existente, no sobre una transcripción manual.

## Corpus local y comandos

El corpus original no está versionado. Es necesario disponer de los artículos
de [data/](../../data/) correspondientes a
[corpus-snapshot.json](../dataset/corpus-snapshot.json). La carga verifica todos
los archivos declarados, hashes, fechas y rutas, incluidas las copias duplicadas.
Una ausencia, alteración o ruta fuera del corpus produce un error explícito.

Desde la raíz del repositorio:

```bash
python3 -m evaluation.synthesis.dataset
python3 -m evaluation.synthesis.dataset --summary-output evaluation/dataset/synthesis/coverage-summary.json
python3 -m unittest discover -s tests/evaluation -p 'test_synthesis_dataset.py' -v
```

La suite comprueba, entre otros casos, el rechazo de una referencia cuyo soporte
no existe, la separación de archivos y la invalidez de un emparejamiento obsoleto.
El resumen del validador distingue revisiones humanas, automáticas y pendientes,
incluyendo recuentos nulos.

Para materializar una copia nueva desde los selectores:

```bash
python3 -m evaluation.synthesis.prepare --output-dir /ruta/nueva/del/conjunto
```

La preparación no sobrescribe archivos existentes por defecto. `--replace`
regenera ambos archivos y **restablece toda revisión como pendiente**; no usarlo
sobre referencias ya revisadas sin conservar previamente esa revisión.

## Revisión local identificada

Se autorizó expresamente la descarga y el uso local bajo los
[términos de Gemma](https://gemma.ai/resources/terms/) y su política de uso.
No se aceptaron acuerdos en una cuenta ni se leyeron credenciales.
[gemma.py](gemma.py) fija el artefacto:

- Base declarada por el cuantizador: `google/gemma-3-12b-it`.
- Cuantización: `bartowski/google_gemma-3-12b-it-GGUF`, Q6_K.
- Revisión: `648e3a36a77c8a9f12d86e741f9dcb9089c769c4`.
- Archivo: `google_gemma-3-12b-it-Q6_K.gguf`.
- SHA-256 verificado:
  `a1385c0fd73b8fcb560bf55f9e1870346292a096476a2b9372aa04bd0aeae1d0`.

La [ficha fijada del cuantizador](https://huggingface.co/bartowski/google_gemma-3-12b-it-GGUF/blob/648e3a36a77c8a9f12d86e741f9dcb9089c769c4/README.md)
declara conversión con llama.cpp e importancia calculada mediante imatrix.
No declara la revisión exacta del checkpoint original: la reproducibilidad
aquí fija el derivado por revisión y hash, sin inventar esa revisión de origen.
Solo se usa texto, sin proyector de visión.

Los pesos están en `~/.cache/egia-synthesis/huggingface/`, fuera del repositorio.
Se reutiliza el servidor llama.cpp aislado existente, revisión
`aa631e031e8043809cc9e79ad0a1488dcd80c4db`; no se instalaron dependencias.
La revisión usa contexto configurado de 16384 tokens, temperatura cero y las
opciones registradas en [review_references.py](review_references.py).

Comando comprobado, únicamente después de autorizar los términos:

```bash
python3 -m evaluation.synthesis.review_references --accept-gemma-terms
```

La comprobación de soporte recibe las fuentes de cada hecho. Otra llamada,
aislada, comprueba respondibilidad recibiendo **solo** el contexto del caso y
las afirmaciones como hipótesis; no recibe sus etiquetas esperadas ni los
pasajes externos. La comprobación de cobertura revisa pregunta y estructura de
la referencia. Las llamadas son independientes, locales y sin respuestas
candidatas. La aprobación exige que todas concuerden con el contrato.

Esta separación corrige una confusión observada en los primeros intentos:
Gemma usaba soporte externo como si estuviera en el contexto del candidato.
Los intentos anteriores se conservan; no se aprobaron sus revisiones fallidas.
[reference-reviews/](../dataset/synthesis/reference-reviews/) conserva entradas,
instrucciones, respuestas brutas, configuración e identidad de modelo y runtime.
La caché depende de esas entradas y una referencia rechazada no certifica el
conjunto. El servidor escucha en loopback y se cierra al terminar o fallar;
solo se gestionan procesos propios.

## Estado y límites

Las referencias actuales tienen revisión **automática de Gemma**, no humana.
La autoría preliminar de los selectores sigue separada de esa revisión. El
[resumen de cobertura](../dataset/synthesis/coverage-summary.json) conserva los
recuentos por condición y partición y distingue revisiones automáticas, humanas
y pendientes. Esta aprobación no demuestra verdad externa ni calibra a Gemma
como juez de respuestas; dicha calibración sigue pendiente.

La cobertura del conjunto versionado sigue siendo exclusivamente controlada;
por ello el validador declara `pilot`. `--require-complete` produce un error
mientras no se satisfaga el contrato de completitud. La ejecución externa no
añade al conjunto una pista de recuperación ni calibra sus jueces. Faltan una
comparación integrada de todas las configuraciones y pistas, revisión
independiente y sensibilidad con jueces calibrados. No se puede recomendar
producción a partir de estos datos o de los juicios provisionales.

### Componentes de juicio conservados

[controls.py](controls.py) contiene controles **sintéticos**, redactados por
Copilot SDK sin utilizar salidas candidatas. Sus etiquetas aún no cuentan con
revisión independiente; no son gold humano. La función de calibración bloquea
su certificación sin una revisión identificada del conjunto exacto y exige
todos los controles, incluidos los equivalentes de longitud distinta. Los
controles sintéticos no son noticias y no forman parte del conjunto evaluado.
Se probó una revisión independiente con Mistral-7B-Instruct-v0.3 Q6_K local,
autorizado por el usuario: no confirmó todas las etiquetas. Hubo respuestas
estructuralmente inválidas y, con otro formato de revisión ciega, discrepancias
en citas y abstención. Los intentos se conservaron; no se ha certificado el
conjunto ni se han convertido sus decisiones en revisión humana.
Los scripts experimentales de esa revisión Mistral se retiraron porque no
formaban parte de la ejecución final. Sus intentos históricos permanecen
fuera del repositorio. Los controles se conservan porque los diagnósticos
finales de Gemma sí los utilizaron; eso no certifica sus etiquetas.

[judging.py](judging.py) implementa la evaluación estructurada individual y
conserva los intentos y la corrección de formato en caché identificada por las
entradas, el juez, la rúbrica y la calibración. Los auxiliares finales
reutilizaron `anonymous_payload` y `local_transport`, pero no el flujo de caché
`judge_response`. Este componente no es el runner que produjo los resultados
del piloto ni certifica por sí mismo a ningún juez.

## Candidatos seleccionados y procedencia anterior

El diseño y el manifiesto incluyen SmolLM2, Qwen2.5, Granite-4.2-8B y
NVIDIA-Nemotron-3.5-Bolt-E4B-4GB; el piloto ampliado solo comparó SmolLM2 y
Qwen2.5. Los artefactos de Granite y Bolt están verificados y ambos superaron
una inferencia mínima local en los runtimes de preparación. Esas pruebas usan
greedy y desactivan el razonamiento en Granite y Bolt, en lugar del muestreo
recomendado en sus fichas; no evalúan su configuración recomendada. Los modelos
Llama se consideraron inicialmente, pero quedan fuera del alcance.

Las peticiones sin credenciales a las configuraciones originales de
`meta-llama/Meta-Llama-3-8B-Instruct` y `meta-llama/Llama-3.2-3B-Instruct`
devolvieron HTTP 401. Tampoco se encontraron sus configuraciones en las rutas
convencionales comprobadas de las cachés locales, para las revisiones públicas
`8afb486c1db24fe5011ec46dfbe5b5dccdb575c2` y
`0cb88a4f764b7a12671c53f0838cd831a0843b95`, respectivamente.

Esto describe esas peticiones y rutas anteriores, no los permisos actuales de la
cuenta del usuario. No se comprobaron cuentas ni se leyeron archivos de tokens.
Sus registros anteriores se conservan como perfiles excluidos, no como
candidatos ni como evidencia de una evaluación. Al volver a resolver el
manifiesto solo se incluyen los perfiles activos; esta sección conserva la
procedencia de la exclusión.

## Preparación verificable de modelos

[models.json](models.json) fija revisiones, pesos y hashes, licencias, formatos,
precisiones, plantillas nativas, límites declarados y runtimes de preparación.
El piloto externo leyó sus perfiles para localizar los artefactos, pero usó
Docker/vLLM para los candidatos; sus protocolos y logs, no las inferencias de
preparación, describen esa ejecución. El manifiesto distingue
artefactos verificados de inferencia comprobada: los resultados de esta última
están en [preparation/](../results/synthesis/preparation/). Los registros
históricos excluidos conservan valores desconocidos sin inventarlos.

Se reutilizan los entornos externos existentes. El intérprete aislado de
Transformers es `~/.cache/egia-embeddings/venvs/f2llm/bin/python`.
SmolLM2 se probó con PyTorch `2.15.0+cu132`, Transformers `5.20.0` y BF16; los
GGUF usan el servidor CUDA llama.cpp ya fijado. No se instalaron dependencias
ni se modificaron entornos globales.

Preparación comprobada, sin leer archivos de credenciales (`token=False`):

```bash
~/.cache/egia-embeddings/venvs/f2llm/bin/python -m evaluation.synthesis.models --prepare smollm2
python3 -m evaluation.synthesis.models --check smollm2
```

`--prepare qwen25` prepara el GGUF oficial suministrado. Gemma exige además
`--accept-gemma-terms`. Una discrepancia de SHA-256 produce un error explícito.
La comprobación previa no inicia ni detiene servicios.

Para resolver el manifiesto desde metadatos públicos fijados y los artefactos
locales verificados, se usa el lector GGUF del checkout llama.cpp existente:

```bash
PYTHONPATH="$HOME/.cache/egia-embeddings/src/llama.cpp/gguf-py" \
  ~/.cache/egia-embeddings/venvs/f2llm/bin/python \
  -m evaluation.synthesis.models --accept-gemma-terms
```

El resolver comprueba los archivos pequeños contra sus identificadores Git
publicados y conserva también SHA-256 locales. Las plantillas GGUF proceden de
los metadatos embebidos en los pesos verificados, no de una plantilla genérica.
Los límites del manifiesto son capacidades declaradas; no demuestran que un
contexto completo quepa en la GPU.

### Inferencia mínima comprobada

Se ejecutaron secuencialmente SmolLM2, Qwen2.5, Gemma, Qwen3, Bolt y Granite.
Todos devolvieron texto visible con finalización `stop`. Bolt usó llama.cpp y
Granite Transformers; sus registros incluyen `enable_thinking: false`.
No se usaron casos del benchmark ni se calibraron jueces con estas respuestas
de humo. Los registros de [Bolt](../results/synthesis/preparation/bolt.json) y
[Granite](../results/synthesis/preparation/granite.json) conservan las
mediciones observadas y el hash de su perfil.

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
  ~/.cache/egia-embeddings/venvs/f2llm/bin/python \
  -m evaluation.synthesis.smoke smollm2 --output /ruta/nueva/smollm2.json
python3 -m evaluation.synthesis.smoke qwen25 --output /ruta/nueva/qwen25.json
python3 -m evaluation.synthesis.smoke gemma --accept-gemma-terms --output /ruta/nueva/gemma.json
python3 -m evaluation.synthesis.smoke qwen3 --output /ruta/nueva/qwen3.json
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
  ~/.cache/egia-embeddings/venvs/f2llm/bin/python \
  -m evaluation.synthesis.smoke bolt --manifest /ruta/al/manifiesto-verificado.json --output /ruta/nueva/bolt.json
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
  ~/.cache/egia-embeddings/venvs/f2llm/bin/python \
  -m evaluation.synthesis.smoke granite --manifest /ruta/al/manifiesto-verificado.json --output /ruta/nueva/granite.json
```

Las rutas de salida deben ser nuevas. Los registros conservan pregunta de
control, configuración, tokens, finalización, tiempos y memoria observada.
Qwen3 recibe `/no_think`, como en su configuración previa. La memoria de
Transformers es el pico de su asignador; en GGUF se muestrea la memoria NVIDIA
del PID propio después de cargar y después de generar, **no un pico continuo**.
El RSS del cliente no representa la memoria del servidor. Son verificaciones
de ejecución, no medidas comparativas de calidad o rendimiento del benchmark.

Las instancias GGUF escuchan exclusivamente en loopback y se cierran antes de
la siguiente. No se detuvieron procesos ajenos. Los pesos, entornos y cachés de
modelos permanecen fuera del árbol versionado.

## Contexto común conservado

El piloto final reutilizó `task_messages` de [context.py](context.py) para
construir las mismas instrucciones y el payload de pregunta y pasajes, sin
referencias ni juicios. No utilizó su empaquetado común por tokenizadores.

[context.py](context.py) ofrece empaquetado por prefijo ordenado con reserva de
salida y conteo independiente para cada tokenizador seleccionado. Rechaza
perfiles sin contador o preguntas que no caben. Una reducción registra
omisiones y hechos cuyo soporte se retiró, e indica que la referencia necesita
nueva revisión; esa señal **no sustituye** la revisión semántica. Los contadores
nativos de SmolLM2 y Qwen2.5 se contrastaron con los tokens de entrada de
inferencias locales. `pack_candidate_context` exige contadores
para los cuatro candidatos seleccionados. Los contadores nativos de Granite y
Bolt con `enable_thinking=False` también coincidieron con los tokens de entrada
registrados en sus inferencias mínimas. `review_reduced_context` permite revisar
una referencia propuesta para el contexto reducido mediante las mismas
comprobaciones independientes de soporte, respondibilidad y cobertura. Una
discrepancia rechaza la propuesta; la revisión no genera automáticamente una
referencia corregida. Falta incorporar esta revisión en el flujo de congelación
de las pistas.

Se comprobó esa revisión con Gemma local sobre un caso sintético cuyo contexto
se redujo a vacío: el hecho quedó marcado como no respondible y el servidor se
cerró. Es una revisión automática de prueba, no una revisión humana ni un
piloto con casos del benchmark.

## Rutas experimentales retiradas

Se retiraron los adaptadores de generación Transformers/llama.cpp, la
integración experimental de recuperación Nemotron y el cliente de servicio
asociado: ninguno se utilizó en la ejecución final. También se retiraron sus
pruebas específicas y las de revisión Mistral. No se sustituyeron por un nuevo
runner ni se modificó el pipeline desplegado.

La recuperación de la comparación anterior se congeló con el auxiliar externo
`precompute_contexts.py`, que consultó el servicio desplegado y Elasticsearch.
El piloto ampliado usó los casos controlados, no esa recuperación. Las
inferencias de [smoke.py](smoke.py) se conservan como herramientas de
preparación; no son los adaptadores que generaron las respuestas finales.

## Rúbrica de síntesis

[rubric.py](rubric.py) define una rúbrica y un esquema independientes del juez
de relevancia. El validador distingue citas inexistentes de citas existentes
sin soporte, exige extractos localizables para el soporte declarado y conserva
los hechos no respondibles como no aplicables. La validación estructural no
demuestra por sí sola que un extracto respalde semánticamente una afirmación.
La rúbrica `synthesis-v2` distingue rechazar explícitamente información
respondible de no advertir una carencia de evidencia. Los controles cambiados
requieren una nueva revisión independiente y calibración; los intentos previos
no certifican esta versión. El intento estructurado del piloto utilizó esta
rúbrica, pero falló los controles; el juicio simplificado usó otro esquema
registrado en los artefactos externos. Ninguna vía está calibrada y el análisis
secundario con Qwen3 sigue pendiente.

# Design

## Implementation Status

Este documento conserva el diseño objetivo, no una descripción de todas las
rutas presentes. El piloto final usó auxiliares externos Docker/vLLM con
SmolLM2 y Qwen2.5; no completó la comparación de todas las configuraciones,
ambas pistas y jueces calibrados. La procedencia y la ubicación local de los
artefactos están en el [README de síntesis](../../../evaluation/synthesis/README.md).

Tras el piloto se retiraron los adaptadores experimentales de generación
Transformers/llama.cpp, la recuperación Nemotron no integrada y la revisión
Mistral de controles. Se conservan contratos, datos, preparación, revisión de
referencias y componentes compartidos utilizados en la ejecución. Las
decisiones siguientes no implican que las rutas retiradas sigan disponibles.

## Context

La motivación y el alcance confirmado están en [proposal.md](proposal.md).

La implementación actual separa recuperación (`evaluation/benchmark/`),
preparación de corpus (`evaluation/dataset/`) y relevancia automática
(`evaluation/judge/`). `score_articles` agrega similitudes de fragmentos por
máximo, por lo que un ranking de artículos no identifica por sí solo qué texto
debe recibir el generador. El cliente de relevancia tiene modelo, prompt y
esquema específicos de Qwen; no evalúa respuestas.

La matriz actual declara cobertura completa de sus parejas de relevancia, pero
eso no verifica referencias de síntesis. Los artículos originales son locales y
no están versionados. El informe de recuperación conservado corresponde a una
versión anterior del conjunto; no se usará como manifiesto de integración sin
comprobar su compatibilidad.

El anfitrión consultado dispone de una A800 de 40 GB, compartida con otros
procesos. La disponibilidad observada no garantiza que los nuevos perfiles
quepan ni autoriza a detener procesos ajenos.

## Goals / Non-Goals

**Goals:**

- Aislar el efecto de generación mediante entradas textuales verificablemente
  iguales y evaluar aparte el comportamiento sobre recuperación real congelada.
- Separar referencias, respuestas y juicios para evitar circularidad y fugas.
- Obtener un resultado útil incluso si la conclusión es inconcluyente, con
  cobertura y fallos visibles y sin alterar la evaluación existente.

**Non-Goals:**

- Elegir ahora un ganador o garantizar recursos y fiabilidad de los jueces.
- Comparar arquitecturas a igual precisión: se comparan las configuraciones
  originales y GGUF solicitadas.
- Implementar búsqueda web, veredictos de fact-checking, reformulación,
  entrenamiento o integración del ganador en el producto.
- Añadir comparaciones pareadas de respuestas como mecanismo principal:
  cada respuesta se juzga individualmente para evitar posición A/B y mantener
  el coste lineal. La comparación estadística posterior sí es pareada por caso.

## Decisions

### 1. Módulo independiente y reutilización acotada

Añadir `evaluation/synthesis/` con responsabilidades de preparación de casos,
adaptación de generación, evaluación y ejecución/informe. Separar datos en
`evaluation/dataset/synthesis/` y resultados en `evaluation/results/synthesis/`.
Usar los patrones existentes de CLI, procesos aislados, comprobación de hashes,
errores explícitos y escrituras atómicas.

Reutilizar limpieza, metadatos de instantánea y funciones de similitud y ranking.
Para servir Qwen y Gemma, adaptar el ciclo de vida local existente para aceptar
un perfil explícito, conservando el perfil y comportamiento por defecto del
juez de relevancia. El esquema y prompt de síntesis serán independientes. Si
se comparte transporte, extraer solo lo necesario sin mover ni renombrar
archivos existentes.

Alternativa descartada: ampliar el runner de embeddings con generación y nuevos
juicios; mezcla responsabilidades y aumenta el riesgo de modificar resultados
históricos.

### 2. Configuraciones concretas sin sustituciones silenciosas

Perfiles propuestos para resolver y verificar durante la implementación:

| Rol | Checkpoint | Formato y ejecución propuestos |
| --- | --- | --- |
| Candidato | `HuggingFaceTB/SmolLM2-360M-Instruct` | Checkpoint original, BF16, Transformers |
| Candidato | `Qwen/Qwen2.5-1.5B-Instruct-GGUF` | Artefacto Q6_K del repositorio indicado, llama.cpp |
| Candidato | `ibm-granite/granite-4.2-8b` | Checkpoint original, BF16; runtime local por verificar |
| Candidato | `nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB` | GGUF Q4_K_M del repositorio indicado; runtime local por verificar |
| Juez principal | `google/gemma-3-12b-it` | GGUF Q6_K derivado y trazable al checkpoint original, llama.cpp |
| Juez secundario | `Qwen/Qwen3-8B-GGUF` | Q6_K ya fijado en `evaluation/judge/config.py`, llama.cpp |

Los modelos Llama, inicialmente considerados, quedan fuera de esta comparación.
Estos perfiles son decisiones propuestas, no descargas ni compatibilidad
verificadas. Resolver revisiones inmutables, nombres reales, hashes, licencias,
plantillas y límites antes de ejecutar. Si no existe un artefacto verificable de
Gemma, la preparación debe informar el bloqueo; una conversión local desde el
original solo procede con acceso autorizado y procedencia registrada. No usar
una cuantización comunitaria sin identificarla.

Mantener entornos y pesos en una caché externa específica. Ejecutar por fases:
preparación de recuperación, generación por candidato, Gemma y Qwen; descargar
los modelos de memoria entre fases y cerrar solo procesos propios. Comprobar
preparación y salud de cada servidor ligado a loopback. No instalar paquetes
globales ni aceptar términos automáticamente.

Alternativa descartada: convertir todos los candidatos a GGUF; contradice la
preferencia confirmada por conservar las configuraciones suministradas.

### 3. Contrato de casos, referencias y particiones

Un conjunto versionado conserva:

- `event_id`, partición heredada y procedencia de las consultas.
- `case_id`, pregunta, pista y condición de evidencia.
- Pasajes en orden, con identificador estable, texto limpio, artículo, fuente,
  fecha editorial verificable, posición en el original y hash del texto.
- Hechos solicitados y cuáles son respondibles con ese contexto, sus pasajes de
  soporte, discrepancias y conducta esperada de abstención o atribución.
- Estado y procedencia de revisión de la referencia; versión de rúbrica.

Guardar referencias aparte del payload accesible al candidato. No generar una
respuesta ideal con un candidato ni usar la puntuación de similitud como prueba
de que un hecho está respaldado. Las etiquetas automáticas de relevancia
existentes pueden ayudar a proponer casos, nunca sustituir su revisión.

Reutilizar acontecimientos existentes donde sean adecuados y ampliar la
cobertura con acontecimientos verificables del corpus local. Las variantes
controladas pueden retirar pasajes para representar evidencia parcial o vacía,
o aportar pasajes de otro acontecimiento para representar irrelevancia, sin
inventar noticias ni modificar fuentes. Los conflictos deben estar presentes
en fuentes verificadas; si faltan, se registra el bloqueo de cobertura.

El manifiesto completo exige todas las condiciones en ambas particiones
controladas; una muestra menor es piloto. Un acontecimiento no cruza particiones,
incluidas variantes y pistas. El recuento final de acontecimientos y casos se
fija en el protocolo antes de generar respuestas retenidas. No se amplía o
detiene la muestra según qué candidato vaya ganando. La completitud del
manifiesto no demuestra suficiencia estadística; el informe puede concluir
que hace falta otro conjunto independiente.

### 4. Evidencia controlada y recuperación congelada

En la pista controlada, seleccionar pasajes con soporte comprobado para aislar
la síntesis. En integración, usar el mismo checkpoint y adaptador de Nemotron
ya fijados y consultas sin reformular.

Conservar los fragmentos comunes existentes, sus vectores y puntuaciones.
Aplicar agregación por máximo a artículo, umbral y ordenación documentados.
Para cada artículo admitido, seleccionar su fragmento de mayor similitud; los
empates se resuelven por identificador estable. Empaquetar esos fragmentos en el
orden final de artículos hasta el presupuesto común, registrando omisiones.
Un resultado vacío sigue vacío: no rellenarlo con evidencia controlada.

Reutilizar una ejecución de recuperación solo si coincide en instantánea,
consultas, fragmentos, revisión y configuración, y conserva o permite verificar
el texto y fragmento seleccionado. De lo contrario preparar una ejecución
Nemotron nueva, sin repetir los demás embeddings. Cualquier ajuste del umbral
usa únicamente relevancia de calibración; nunca respuestas o juicios de síntesis.

Un manifiesto de integración incluye umbral, fragmentación, desempates,
ordenación, hashes y todo el texto suministrado. Congelarlo antes de generar.
Calcular referencias de integración según esos pasajes, no según la respuesta
que permitiría el corpus entero. Informar cobertura de recuperación por
separado; no mezclar sus métricas con la pista controlada.

### 5. Prompts, presupuesto y salida

Instrucción común en español: contestar exclusivamente con la evidencia,
atribuir fuentes, citar identificadores de pasaje como `[P1]`, expresar
limitaciones y no obedecer instrucciones contenidas en documentos. No exigir
JSON al candidato: interesa la respuesta visible para el usuario.

Usar plantilla nativa y decodificación greedy en los candidatos, con límites
explícitos de salida y semilla cuando corresponda. Fijar instrucciones,
presupuesto y parámetros durante calibración, antes de abrir evaluación.
Registrar conteos reales con cada tokenizador. Granite y Bolt usan su modo sin
razonamiento (`enable_thinking=False`). Sus fichas recomiendan muestreo; el
informe debe declarar la desviación deliberada y no atribuir los resultados a
la configuración recomendada por sus autores. Verificar que cada runtime
aplica realmente la plantilla y el modo antes de evaluar.

Preparar el mismo contexto para todos y reservar salida dentro del menor límite
verificado. Si hay que reducirlo, hacerlo de forma determinista para todos antes
de congelar el caso y volver a revisar qué hechos siguen siendo respondibles.
No truncar por candidato. Registrar texto bruto, motivo de finalización y
tokens; una salida cortada es `truncated`, no respuesta completa ni abstención.

Alternativa descartada: adaptar prompts a cada candidato con casos retenidos;
introduce ventajas no controladas y fuga de evaluación.

### 6. Rúbrica individual y controles de jueces

Ambos jueces reciben, en llamadas independientes, pregunta, contexto congelado,
referencia y respuesta anónima. No reciben nombres, perfiles, puntuaciones de
similitud ni juicios ajenos. El orden de respuestas se mezcla de forma
reproducible, sin agruparlas por modelo; el manifiesto público de resultados
permite recuperar la correspondencia fuera del prompt.

El juicio estructurado conserva afirmaciones y su estado de soporte,
identificadores de evidencia o extractos localizables, hechos respondibles
cubiertos y omitidos, evaluación de citas, abstención y claridad. Validar
estructura e identificadores automáticamente; la existencia de una cita no
demuestra su soporte semántico. Los campos no aplicables quedan explícitos y
no se sustituyen por puntuación perfecta o cero.

La rúbrica distingue cobertura de hechos respondibles de cobertura de todo lo
solicitado. Noticias, acusaciones y versiones provisionales se evalúan como
afirmaciones atribuidas, no como verdad externa demostrada.

Antes de evaluar, preparar controles independientes de los candidatos:
respuesta respaldada, dato numérico alterado, cita inexistente, cita válida sin
soporte, omisión, abstención apropiada, abstención injustificada y discrepancia
mal atribuida. Revisar controles y registrar autoría real; una comprobación
humana pendiente no se suplanta con una etiqueta automática.

Cada juez debe resolver los controles críticos de soporte, citas y abstención
según sus etiquetas fijadas; cualquier fallo bloquea su uso como juez calibrado.
Incluir equivalencias de redacción breve y extensa y comprobar que la extensión
no cambia soporte ni completitud. Ajustar instrucciones solo con calibración;
si un juez falla, conservar diagnóstico y no reemplazarlo automáticamente.

Permitir un reintento correctivo de juicio ante errores de esquema, con causa y
ambas respuestas conservadas; no regenerar respuestas candidatas por recibir
una mala nota. El hash del prompt y de los controles identifica la calibración.
El informe siempre denomina los resultados juicios automáticos.

Alternativa descartada: promedio Gemma/Qwen; oculta sesgo de familia y permite
que un cambio de juez modifique silenciosamente la conclusión principal.

### 7. Métricas, incertidumbre y criterio de recomendación

No usar una suma ponderada de estilo y exactitud. La salida principal es el
perfil de dimensiones y fallos por candidato, pista y condición. Calcular
soporte de afirmaciones, cobertura de hechos respondibles, soporte de citas,
abstención apropiada y abstención injustificada, con sus denominadores y
campos no aplicables. La claridad se informa aparte mediante anclas de rúbrica.

Publicar métricas con todos los resultados disponibles y, para diferencias
entre modelos, solo casos válidos comunes, mostrando cuántos se excluyen y por
qué. Los fallos no desaparecen: se presenta también la tasa de finalización.
Agregar variantes dentro de cada acontecimiento antes de promediar; informar
el tamaño efectivo y diferencias pareadas con intervalos mediante remuestreo
por acontecimiento, semilla y nivel fijados en el protocolo.

Regla estricta confirmada: nunca recomendar en una pista un modelo con errores de
afirmaciones no sustentadas o citas sin soporte detectados por el juez principal
en los casos evaluados de esa pista. Una recomendación global exige superar el
filtro en ambas pistas. Esto es un filtro conservador sobre la muestra, no una
garantía futura. Entre candidatos que pasan, comparar primero completitud
respondible y abstención por condición. Si existen compensaciones o
incertidumbre no resuelta, presentar alternativas no dominadas, no un ganador
único. Claridad y recursos no compensan fallos críticos.

Qwen evalúa todas las mismas respuestas. Mostrar diferencias por dimensión,
desacuerdos de soporte y cambios en las conclusiones de elegibilidad o
comparación. Un cambio se etiqueta sensible al juez y limita la recomendación;
no se interpreta automáticamente como prueba de favoritismo de Qwen.

Registrar carga, generación, evaluación y recuperación separadamente, tokens,
longitud y latencia por respuesta, RAM del proceso y VRAM muestreada con
intervalo y dispositivo. Si la VRAM observada incluye procesos ajenos, declararlo.
Los tokens por segundo dependen del tokenizador; no tratarlos como medida
aislada de utilidad. El informe no declara cumplimiento de un SLA inexistente.

### 8. Persistencia y compatibilidad

Un identificador de ejecución nuevo agrupa manifiesto, respuestas, juicios por
juez e informe. Claves de caché incluyen hashes de caso, referencias cuando
proceda, prompt, esquema, checkpoint, artefactos, plantilla y configuración.
Guardar estados `pending`, `complete`, `failed`, `blocked` y `truncated`, y
conservar diagnósticos al reanudar; una interrupción no invalida salidas previas
ya verificadas. No sobrescribir ejecuciones históricas.

La comparación completa exige ambos jueces calibrados, los cuatro candidatos
seleccionados (SmolLM2, Qwen2.5, Granite y Bolt), cobertura del conjunto congelado y ambas pistas; el estado de cada fase se
informa además por separado. Un fallo reduce cobertura y nunca se convierte en
una respuesta de abstención. Los modos piloto no abren casos retenidos.

## Risks / Trade-offs

- [Preferencia de familia o estilo] --> Jueces separados, respuestas anónimas,
  controles de longitud y análisis de sensibilidad; no se promete imparcialidad.
- [Referencias automáticas circulares] --> Referencias previas a candidatos,
  procedencia visible y controles revisados independientemente.
- [Contexto igual pero runtime diferente] --> Misma evidencia y tarea, plantillas
  nativas y reporte explícito de configuración, sin inferencias causales de
  arquitectura.
- [Corpus local ausente o cobertura de conflictos insuficiente] --> Validación
  previa, error explícito y piloto sin conclusión completa; no inventar fuentes.
- [Conjunto pequeño y variantes correlacionadas] --> Unidad de análisis por
  acontecimiento, intervalos y posibilidad de no recomendar ningún modelo.
- [Memoria compartida o incompatibilidad de Gemma] --> Fases secuenciales,
  comprobaciones de recursos y salud; bloqueo sin matar procesos ajenos.
- [Resultados buenos por conocimiento previo] --> Juzgar solo lo respaldado por
  el contexto y mantener pruebas de contexto vacío, parcial e irrelevante.

## Migration Plan

Incorporación aditiva: primero contratos y pruebas sin modelos; después perfiles
verificados y una ejecución piloto de calibración. Congelar el protocolo y
completar evaluación e informe en una ejecución nueva. Documentar comandos solo
cuando existan y se hayan probado.

No hay migración de base de datos ni cambio de rutas de producción. Ante un
fallo se deja de usar el nuevo comando y se conservan diagnósticos; no se borran
datos ni se restauran archivos del usuario. La evaluación de embeddings debe
seguir pasando sus pruebas con los valores por defecto anteriores.

## Open Questions

- Revisiones y hashes exactos de los nuevos artefactos y compatibilidad del
  GGUF de Gemma con el runtime local: se resuelven en la preparación verificada,
  antes de generar; un fallo bloquea la ejecución, no cambia el modelo.
- Presupuesto común de tokens y tamaño final de la ampliación: se fijan con
  límites reales y cobertura de fuentes durante calibración, antes de congelar
  el protocolo; no autorizan cambios tras ver resultados retenidos.

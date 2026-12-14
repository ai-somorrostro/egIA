# Design

## Context

Consulta `proposal.md` para la motivación y `specs/evaluacion-embeddings-noticias/spec.md` para el contrato de comportamiento. El benchmark actual usa cuatro consultas sobre una instantánea de 103 artículos, guarda juicios humanos y automáticos en `evaluation/dataset/judgments.json`, y calibra umbrales en una partición de acontecimientos antes de informar resultados sobre otra. El validador de anotaciones permite un solo juicio por pareja consulta-artículo, así que el conjunto histórico mixto no puede guardar también un segundo juicio AI-only para la misma pareja.

El benchmark y los adaptadores de modelos actuales se ejecutan localmente. El juez debe respetar ese límite: el texto de los artículos permanece en el equipo local y no se utiliza ningún servicio de inferencia alojado.

## Goals / Non-Goals

**Objetivos:**

- Ampliar el conjunto a un mínimo de 15 consultas y separar calibración y evaluación por acontecimiento.
- Producir una matriz AI-only consistente y completa, preservando sin cambios los juicios mixtos existentes.
- Permitir reanudar y auditar los juicios locales, y garantizar que las métricas del benchmark solo consumen la matriz AI-only.
- Mantener identificables las ejecuciones anteriores y la instantánea actual del corpus.

**Fuera de alcance:**

- Seleccionar o integrar el asistente generativo que responderá a usuarios.
- Cambiar los candidatos de embeddings, el algoritmo de recuperación, el almacenamiento de producción o el flujo de ingesta.
- Presentar los juicios del LLM como gold humano o como hechos verificados objetivamente.
- Reducir el corpus de artículos para mejorar las métricas de recuperación.

## Decisions

### Consultas ligadas a acontecimientos y partición cerrada

Primero se inventarían los artículos elegibles y se definirían al menos 15 preguntas distintas y respondibles en español a partir de esa instantánea. Se procurará usar una consulta por acontecimiento; si varias consultas cubren el mismo hecho, permanecerán en la misma partición y se informarán tanto el número de consultas como el de acontecimientos. Se conservarán las asignaciones actuales y se añadirán suficientes acontecimientos para alcanzar al menos cinco consultas de calibración y diez de evaluación. Se priorizarán 15 acontecimientos distintos cuando la instantánea lo permita; si no, se declarará el menor número de acontecimientos independientes en vez de contar paráfrasis como evidencia independiente.

Cada consulta incluirá una respuesta esperada breve o una rúbrica de relevancia para que el juez diferencie los artículos que responden de los que solo mencionan el tema. Las consultas y las particiones se fijarán antes de generar juicios o ejecutar candidatos de embeddings. Los umbrales usarán solo juicios de calibración; los juicios de evaluación no se utilizarán para seleccionar umbrales.

### Conjunto AI-only independiente

Se mantendrá `judgments.json` sin cambios como conjunto histórico, incluidos sus juicios humanos existentes. Se creará un archivo independiente `judgments-ai.json` con la matriz completa de consultas y artículos del nuevo benchmark. Se volverán a generar los juicios automáticos de todas las parejas elegibles con una única configuración fija del juez, en lugar de mezclar revisiones previas creadas con hashes de instrucciones o versiones de instantánea diferentes.

Para la instantánea actual de 103 artículos, 15 consultas implican hasta 1.545 revisiones de parejas. El tamaño exacto de la matriz se calculará a partir del número de consultas y artículos elegibles, no se fijará en el código. El ejecutor del benchmark leerá `judgments-ai.json`; los juicios históricos seguirán disponibles para consulta separada y quedarán excluidos de la calibración y de las métricas AI-only.

### Juez local, ciego y trazable

Se ejecutará localmente un modelo juez fijado, con parámetros de inferencia constantes e instrucciones versionadas. Recibirá la consulta, su rúbrica de relevancia y el texto íntegro del artículo. No recibirá nombres de modelos de embeddings, puntuaciones, posiciones ni resultados de filtros de candidatos. Su salida estructurada incluirá relevancia binaria, enfoques aplicables, extractos de evidencia exactos y razonamiento conciso. Los extractos se validarán contra el artículo fuente.

Se registrarán el modelo y la revisión del juez, el runtime y sus parámetros, la versión y el hash de las instrucciones, el identificador de instantánea, los identificadores de consulta y artículo, y el hash del contenido fuente por pareja o lote. Las decisiones completas se guardarán en caché usando estas entradas para reanudar ejecuciones interrumpidas sin cambiar etiquetas silenciosamente. Una salida inválida o ausente será un error explícito o permanecerá sin revisar; nunca se convertirá en negativa. Se podrá usar un segundo juez local para una muestra diagnóstica o para discrepancias, pero sus decisiones permanecerán separadas de las etiquetas canónicas y se informará el acuerdo.

### Métricas e reportes

Cada candidato de embeddings se calibrará únicamente con las parejas AI-only de calibración, y las métricas comparativas de recuperación se calcularán solo con las parejas AI-only de evaluación. El informe incluirá consultas y acontecimientos únicos por partición, cobertura de la matriz, procedencia del juez y resultados por consulta. Las etiquetas y las conclusiones de ausencia de respuesta se describirán como juicios automáticos, no como gold humano. Una ejecución con juicios incompletos o candidatos de embeddings fallidos se marcará explícitamente como parcial.

## Risks / Trade-offs

- [Riesgo] El juez puede cometer errores sistemáticos y aparentar más certeza de la que merece → Mitigación: mantener resultados identificados como AI-only, guardar evidencia textual, registrar versión e instrucciones, y medir acuerdo con una revisión automática independiente de una muestra.
- [Riesgo] Muchas parejas consulta-artículo aumentan el tiempo de inferencia local → Mitigación: permitir ejecución por lotes, persistir resultados parciales y reanudar únicamente cuando coincidan los hashes de entrada, juez e instrucciones.
- [Riesgo] Varias consultas del mismo acontecimiento inflan el tamaño aparente de evaluación → Mitigación: separar por acontecimiento, informar el número de eventos independientes y no repartir variantes entre particiones.
- [Riesgo] La instantánea local o los pesos necesarios pueden no estar disponibles en otra máquina → Mitigación: conservar manifiesto y hashes, documentar la ruta reproducible del corpus y fallar claramente ante fuentes ausentes o alteradas.
- [Riesgo] No haya suficientes acontecimientos elegibles en la instantánea actual → Mitigación: auditar la cobertura antes de juzgar; si hace falta ampliar el corpus, crear una nueva instantánea identificada y regenerar toda la matriz AI-only sobre ella.

## Migration Plan

1. Añadir y validar las consultas, los acontecimientos y sus particiones sin eliminar datos históricos.
2. Generar localmente `judgments-ai.json` para todas las parejas elegibles; conservar como incompletos los fallos y no sobrescribir `judgments.json`.
3. Cambiar el ejecutor para consumir explícitamente el conjunto AI-only y producir un directorio nuevo de resultados, manteniendo inmutables las ejecuciones anteriores.
4. Ejecutar validaciones y pruebas; después, ejecutar los candidatos disponibles y registrar cualquier fallo como resultado parcial.

Reversión: volver a invocar el ejecutor anterior sobre `judgments.json`. Los nuevos archivos de consultas, juicios y resultados se conservan para trazabilidad; no se borran ni se reescriben los informes históricos.

## Open Questions

- Qué checkpoint y runtime local satisfacen mejor el límite de contexto, la disponibilidad de memoria y la generación estructurada. Debe decidirse y fijarse antes de producir la matriz completa; no cambia el requisito de ejecución local.

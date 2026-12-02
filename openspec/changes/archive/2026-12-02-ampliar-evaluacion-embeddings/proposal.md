# Proposal

## Why

La evaluación actual usa cuatro consultas sobre una instantánea de 103 artículos y ofrece poca evidencia para comparar la recuperación y calibrar la abstención. Este cambio ampliará el benchmark a un mínimo de 15 consultas y generará juicios automáticos reproducibles sobre el texto completo, manteniendo los juicios humanos existentes separados y preservados.

## What Changes

- Ampliar el conjunto a un mínimo de 15 consultas con variedad de acontecimientos y formas de preguntar, usando la instantánea identificable existente como universo inicial.
- Separar calibración y evaluación por acontecimiento, con un objetivo inicial de cinco consultas de calibración y diez de evaluación.
- Crear una matriz AI-only de juicios por consulta y artículo, revisada localmente con un LLM juez ciego a los rankings y puntuaciones de los modelos de embeddings; el texto de los artículos no se enviará a servicios externos.
- Registrar evidencia, razonamiento, versión del juez, instrucciones, instantánea y cobertura; conservar las etiquetas humanas actuales en un conjunto separado y no tratarlas como parte de las métricas AI-only.
- Actualizar validación, benchmark, informes y documentación para identificar resultados basados exclusivamente en juicios automáticos y exponer la cobertura de revisión.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `evaluacion-embeddings-noticias`: ampliar los requisitos del conjunto de consultas, la partición por acontecimiento y la evaluación reproducible mediante un conjunto de juicios automáticos independiente.

## Impact

- Datos y validación en `evaluation/dataset/`, incluidos consultas, particiones y juicios.
- Ejecución, métricas e informes en `evaluation/benchmark/`.
- Pruebas de anotaciones y benchmark en `tests/evaluation/`.
- Documentación del conjunto de datos y del benchmark.
- No cambia la ingesta ni integra embeddings en producción. La instantánea del corpus no se amplía en este cambio salvo que la revisión de acontecimientos revele que no hay suficientes consultas válidas en los artículos elegibles.

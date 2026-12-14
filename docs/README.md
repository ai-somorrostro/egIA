# Documentación de egIA

## Empezar y operar

- [README del proyecto](../README.md): arquitectura, arranque resumido y enlaces.
- [Despliegue y operación](despliegue.md): requisitos, servicios externos,
  configuración, primera ingesta, comprobaciones, pruebas y recuperación.
- [API y portal](api.md): rutas, ejemplos de petición, estados y límites.

## Arquitectura y diseño

- [Guía del pipeline (PDF)](guia-pipeline/diseno_pipeline.pdf) y
  [fuente LaTeX](guia-pipeline/main.tex).
- [Diseño de PostgreSQL](design/postgresql_schema.md),
  [guía de PostgreSQL (PDF)](guia-postgres/diseno_postgresql.pdf) y
  [fuente LaTeX](guia-postgres/main.tex).
- [Diseño y operación de Elasticsearch](design/elasticsearch_cluster.md) y
  [catálogo de consultas](../storage/elastic/queries/README.md).
- [Modelos seleccionados](models/modelos-seleccionados.md).
- [Informe del asistente (PDF)](informe-asistente/main.pdf) y
  [fuente LaTeX](informe-asistente/main.tex): diseño, evaluación y riesgos.

Los PDF y sus métricas describen el momento en que se elaboraron; no son una
medición del despliegue actual.

## Evaluación y reproducibilidad

- [Informes de benchmarks](benchmarks/), con sus métodos y limitaciones.
- [Dataset y anotaciones](../evaluation/dataset/README.md),
  [preparación de modelos](../evaluation/models/README.md),
  [benchmark de embeddings](../evaluation/benchmark/README.md) y
  [evaluación de síntesis](../evaluation/synthesis/README.md).

No todos los resultados y ejecutores de los benchmarks de síntesis y de la
comparación ampliada de embeddings están incluidos en un clon. Cada informe
indica la ubicación de su evidencia y sus límites de reproducibilidad.

## Contexto histórico

- [Bases originales del proyecto](bases_del_proyecto.md): requisitos iniciales,
  incluidos comportamientos que difieren de la implementación actual.
- [OpenSpec](../openspec/): especificaciones y propuestas; una propuesta no
  implica por sí sola que la funcionalidad esté implementada.

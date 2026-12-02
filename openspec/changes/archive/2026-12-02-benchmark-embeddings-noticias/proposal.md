# Proposal

## Why

egIA necesita elegir un modelo de embeddings para recuperar noticias relacionadas con una consulta, pero todavía no dispone de una evaluación reproducible con su propio corpus. La selección debe considerar tanto la recuperación del acontecimiento como la actualidad y la variedad de enfoques de la cobertura.

## What Changes

- Preparar una instantánea del corpus de noticias del repositorio y un conjunto de referencia con propuestas automáticas y revisión final explícitamente atribuida a IA sobre el texto completo de cada artículo; conservar separadas las propuestas, las revisiones automáticas y los juicios revisados por personas, con trazabilidad de evidencia y versiones. Informar los juicios automáticos como tales, nunca como etiquetas gold humanas.
- Excluir de la instantánea evaluable los recortes que solo contienen vídeo, conservando los originales disponibles y un registro reproducible de las exclusiones. Para el recorte de Asensio ya ausente y cuya eliminación se ha aceptado, conservar sus metadatos históricos y declarar que no se han vuelto a verificar sus bytes.
- Preparar entornos aislados, dependencias y pesos para evaluar Nomic Embed v2 MoE, Nemotron 3.5 Embed 8B BF16, F2LLM-v2-8B BF16 y Harrier OSS v1 27B Q6_K corregido.
- Evaluar la recuperación de artículos y, por separado, una ordenación común que priorice la actualización más reciente y favorezca la variedad de enfoques.
- Registrar métricas de calidad y recursos, configuraciones, limitaciones y resultados para comparar los candidatos de manera reproducible.
- Documentar la preparación, la ejecución, la revisión de anotaciones y la interpretación de resultados.

Fuera de alcance: integrar el modelo ganador en producción, ejecutar fact-checking, incorporar corpus externos y evaluar el modelo generativo Qwen excluido.

## Capabilities

### New Capabilities

- `evaluacion-embeddings-noticias`: preparación y evaluación reproducible de embeddings para recuperar y comparar cobertura de noticias.

### Modified Capabilities

Ninguna.

## Impact

- Trabajo previsto en `evaluation/`, documentación y configuración de dependencias y entornos de evaluación.
- Descarga de pesos y uso de GPU local; las necesidades reales de memoria y compatibilidad deben verificarse.
- Uso de bibliotecas y runtimes por modelo, incluidos vLLM cuando sea compatible y `llama.cpp` para Harrier GGUF; revisar las licencias y versiones antes de instalar.
- No se modifican las API ni el flujo de producción.

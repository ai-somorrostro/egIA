# Proposal

## Why

egIA ha seleccionado Qwen2.5 1.5B Instruct como modelo redactor y necesita
servirlo junto al modelo de embeddings para futuras integraciones. El piloto
identificó limitaciones de calidad que el despliegue no resuelve.

## What Changes

- Incorporar a Docker Compose un servicio de inferencia independiente que
  arranque automáticamente y sirva el Qwen Q6_K GGUF probado.
- Descargar el modelo y su tokenizador fijados en el primer arranque y
  reutilizar una caché persistente.
- Verificar la salud, una generación real y la coexistencia con el servicio
  existente de embeddings, incluyendo el arranque en frío.
- Documentar configuración, uso, limitaciones y resolución de fallos.

## Capabilities

### New Capabilities

- `servicio-redactor-local`: disponibilidad y operación local del modelo
  redactor mediante un endpoint de inferencia.

### Modified Capabilities

Ninguna.

## Impact

- Compose, configuración de inferencia, almacenamiento de artefactos y
  documentación operativa; consumo compartido de GPU con embeddings.
- El servicio expone una interfaz de inferencia para futuros clientes, pero
  quedan fuera de alcance FastAPI, el agente y el flujo de recuperación.
- No modifica ni completa el benchmark de síntesis y no valida la calidad del
  modelo para producción.

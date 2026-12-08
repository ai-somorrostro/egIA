# Proposal

## Status

El piloto ampliado terminó con SmolLM2 y Qwen2.5, pero no implementa por completo
esta propuesta. La generación se hizo con auxiliares Docker/vLLM y los juicios
de Gemma no superaron los controles. Los scripts y resultados finales siguen
fuera del repositorio; su ubicación y límites se documentan en el
[README de síntesis](../../../evaluation/synthesis/README.md).

Se retiraron las rutas experimentales de generación, recuperación Nemotron y
revisión Mistral que no se usaron en esa ejecución. Las capacidades descritas a
continuación siguen siendo el alcance propuesto, no una declaración de
cumplimiento del piloto. El cambio no está archivado ni sincronizado.

## Why

egIA ha seleccionado Nemotron para recuperar noticias, pero necesita comparar modelos que redacten respuestas fieles a los textos recuperados. El juez de relevancia existente pertenece a Qwen, familia de uno de los candidatos, por lo que reutilizarlo como único juez de respuestas introduciría un riesgo de preferencia no medido.

## What Changes

- Incorporar un benchmark local de síntesis, sin reformulación de consultas, decisiones del agente ni llamadas a herramientas.
- Comparar `HuggingFaceTB/SmolLM2-360M-Instruct`, `Qwen/Qwen2.5-1.5B-Instruct-GGUF`, `ibm-granite/granite-4.2-8b` y `nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB`. Conservar el checkpoint original de SmolLM2 y Granite y el formato GGUF de Qwen y Bolt; interpretar los resultados como comparación de configuraciones de modelo e inferencia. Los modelos Llama quedan fuera de esta comparación.
- Congelar preguntas y pasajes idénticos para todos los candidatos, con una pista controlada de síntesis y otra de integración con recuperación real de Nemotron, informadas por separado.
- Preparar referencias de respuesta independientes de las salidas candidatas, particiones por acontecimiento y casos de evidencia suficiente, parcial, irrelevante, ausente, contradictoria y multifuente.
- Evaluar fundamentación, completitud, citas, abstención y claridad en español mediante Gemma 3 12B Instruct como juez principal provisional y Qwen3 como análisis secundario de sensibilidad, sin promediar sus veredictos.
- Registrar procedencia, cobertura, errores, latencia, memoria e incertidumbre; condicionar cualquier recomendación a un protocolo congelado antes de evaluar.
- Aplicar la política estricta confirmada: una afirmación factual o cita sin soporte detectada por el juez principal impide recomendar ese candidato; se admite no recomendar ninguno y se informa cualquier discrepancia del juez secundario.

## Capabilities

### New Capabilities

- `evaluacion-sintesis-noticias`: comparación reproducible de respuestas basadas en noticias, con evidencia congelada, jueces locales diferenciados y análisis de calidad y recursos.

### Modified Capabilities

Ninguna. La evaluación de embeddings conserva sus requisitos, datos y comandos.

## Impact

- Nuevos componentes acotados bajo `evaluation/synthesis/`, datos de síntesis separados bajo `evaluation/dataset/` y resultados en un espacio propio.
- Reutilización selectiva de limpieza, validación de instantáneas, recuperación y patrones de ejecución local de `evaluation/benchmark/` y `evaluation/judge/`, sin convertir el juez de relevancia en juez de respuestas de forma implícita.
- Pruebas focalizadas bajo `tests/evaluation/` y documentación de preparación, ejecución e interpretación.
- Pesos, entornos y cachés fuera del repositorio. Acceso, licencias, revisiones y recursos requieren verificación antes de descargar o ejecutar; esta propuesta no acepta términos.
- Fuera de alcance: despliegue en producción, modificación del agente o de la API, nuevo benchmark de embeddings, scraping, ajuste fino y proclamación anticipada de un ganador.

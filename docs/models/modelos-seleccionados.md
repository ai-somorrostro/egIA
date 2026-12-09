# Modelos seleccionados

| Función | Modelo seleccionado | Estado |
|---|---|---|
| Embeddings | `nvidia/Nemotron-3.5-Embed-8B-BF16` | Valor predeterminado del servicio vLLM y del cliente de embeddings |
| Redactor | `Qwen/Qwen3-8B-GGUF`, `Qwen3-8B-Q6_K.gguf` | Seleccionado; servicio de redacción pendiente de implementar |

Para embeddings, `EMBEDDING_MODEL` puede sobrescribir el valor predeterminado.
El servicio existente usa pooling MEAN, `bfloat16`, contexto máximo de 8192
tokens y `gpu_memory_utilization=0.5`. El cliente formatea las entradas y
trunca y normaliza los vectores a 1024 dimensiones. Si se cambia de modelo o
configuración, hay que comprobar la compatibilidad con los embeddings ya
indexados; no basta con que coincida el número de dimensiones.

Para el redactor se selecciona la revisión GGUF
`7c41481f57cb95916b40956ab2f0b139b296d974`, con SHA-256
`cb042ccd76795a8830d6be6bd4165245847cc68e41797b13bd61aed4c2cfbce6`.
La selección no configura ni inicia un servicio. En el
[benchmark de Qwen3 Q6_K](../benchmarks/llm-qwen3-q6-20261209.md) arrancó
con `gpu_memory_utilization=0.4` y contexto máximo de 8192 tokens, pero sin el
servicio de embeddings. Quedan pendientes la prueba de coexistencia real y la
validación bajo carga; las puntuaciones de calidad del juez no calibrado no
certifican su uso en producción.

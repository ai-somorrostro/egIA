# Modelos seleccionados

| Función | Modelo seleccionado | Estado |
|---|---|---|
| Embeddings | `nvidia/Nemotron-3.5-Embed-8B-BF16` | Valor predeterminado del servicio vLLM y del cliente de embeddings |
| Redactor | `Qwen/Qwen3-8B-GGUF`, `Qwen3-8B-Q6_K.gguf` | Servicio de redacción `vllm-llm` en Docker Compose |

Para embeddings, `EMBEDDING_MODEL` puede sobrescribir el valor predeterminado.
El servicio existente usa pooling MEAN, `bfloat16`, contexto máximo de 8192
tokens y `gpu_memory_utilization=0.5`. El cliente formatea las entradas y
trunca y normaliza los vectores a 1024 dimensiones. Si se cambia de modelo o
configuración, hay que comprobar la compatibilidad con los embeddings ya
indexados; no basta con que coincida el número de dimensiones.

Para el redactor se selecciona la revisión GGUF
`7c41481f57cb95916b40956ab2f0b139b296d974`, con SHA-256
`cb042ccd76795a8830d6be6bd4165245847cc68e41797b13bd61aed4c2cfbce6`.
Docker Compose usa esta cuantización para `vllm-llm`, con el tokenizador del
modelo base, el complemento GGUF de vLLM y el razonamiento desactivado por
defecto, como en el benchmark. La API se conecta por defecto a
`http://vllm-llm:8000/v1`; el puerto del host se configura con `LLM_PORT`.
En Compose, `LLM_MODEL` cambia el nombre expuesto por el servicio, no los pesos
cargados por `docker/llm/serve.py`. La API recibe `DOCKER_LLM_MODEL` y
`DOCKER_LLM_BASE_URL` a través de Compose, con valores predeterminados
`Qwen/Qwen3-8B-GGUF` y `http://vllm-llm:8000/v1`. Si se modifica el nombre
servido, `DOCKER_LLM_MODEL` debe coincidir. `LLM_MODEL` y `LLM_BASE_URL` en
`.env` no sustituyen por sí solos esos valores de la API en Compose. Fuera de
Compose, la API lee `LLM_MODEL` y `LLM_BASE_URL` directamente; sin `LLM_MODEL`
usa `Qwen/Qwen2.5-1.5B-Instruct`.

En el
[benchmark de Qwen3 Q6_K](../benchmarks/llm-qwen3-q6-20261209.md) arrancó
con `gpu_memory_utilization=0.4` y contexto máximo de 8192 tokens, pero sin el
servicio de embeddings. La prueba no demuestra coexistencia real ni capacidad
bajo carga; las puntuaciones de calidad del juez no calibrado no certifican su
uso en producción.

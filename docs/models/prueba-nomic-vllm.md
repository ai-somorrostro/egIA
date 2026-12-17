# Prueba de funcionamiento de Nomic Embed v2 MoE con vLLM

## Objetivo y conclusión

El 16 de diciembre de 2026 se comprobó que
[`nomic-ai/nomic-embed-text-v2-moe`](https://huggingface.co/nomic-ai/nomic-embed-text-v2-moe)
funciona con vLLM en la configuración descrita a continuación. El servidor
devolvió dos embeddings de 768 dimensiones y ambos coincidieron con la
referencia de Transformers con una similitud coseno superior a 0,999999.

Esta fue una **prueba de funcionamiento**, no un benchmark de rendimiento.
No se midieron latencia, throughput ni calidad de recuperación.

## Entorno

La instalación de vLLM se realizó en un entorno virtual nuevo, fuera del
proyecto, con `pip install -U vllm` y sin fijar la versión de Transformers.
La referencia se ejecutó en otro entorno virtual, en CPU. Las cachés de la
prueba también se aislaron de las existentes.

| Componente | Prueba vLLM | Referencia |
| --- | --- | --- |
| Python | 3.12.3 | 3.12.3 |
| vLLM | 0.35.0 | No utilizado |
| PyTorch | 2.14.0+cu130 | 2.4.1+cpu |
| Transformers | 5.25.1 | 4.44.2 |
| Dispositivo | NVIDIA A800 de 40 GiB | CPU |

El controlador NVIDIA era 580.178.04 y PyTorch de vLLM usaba CUDA 13.0.
El puerto 8000 estaba ocupado y la GPU se compartía con otros procesos, por lo
que se utilizó el puerto 18073 y se limitó la reserva de GPU al 7 %.

La revisión del modelo descargada fue
`1066b6599d099fbb93dfcb64f9c37a7c9e503e85`. Para la referencia se fijó
también la revisión `7710840340a098cfb869c4f65e87cf2b1b70caca` del código
remoto `nomic-ai/nomic-bert-2048`. El comando de vLLM no fijaba revisiones.

## Servidor y petición

El comando ejecutado en el entorno de vLLM fue:

```bash
vllm serve nomic-ai/nomic-embed-text-v2-moe \
  --trust-remote-code --dtype float32 \
  --host 127.0.0.1 --port 18073 --gpu-memory-utilization 0.07
```

vLLM reconoció la arquitectura `NomicBertModel`, seleccionó el runner de
pooling y arrancó el endpoint de embeddings. El servidor se consultó con:

```bash
curl -fsS http://127.0.0.1:18073/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d '{"model":"nomic-ai/nomic-embed-text-v2-moe","input":["search_document: Hola mundo","search_query: ¿qué es un embedding?"]}'
```

La respuesta incluyó dos vectores de 768 componentes, todos finitos. Durante el
arranque se hizo un sondeo antes de que el servidor estuviese listo y produjo
este error completo; la petición posterior de embeddings sí tuvo éxito:

```text
curl: (7) Failed to connect to 127.0.0.1 port 18073 after 0 ms: Couldn't connect to server

HTTP 000
```

No fue necesario probar `--task embed`, `float16` ni `bfloat16`.

## Comparación con Transformers

Se cargó el mismo checkpoint en CPU mediante `AutoModel` y `AutoTokenizer`,
con `trust_remote_code=True`, las revisiones fijadas indicadas arriba y
`use_safetensors=True`. Para los mismos textos y prefijos se aplicaron
tokenización con padding y truncado a 512 tokens, mean pooling con máscara de
atención y normalización L2. Después se compararon los vectores con los de
vLLM mediante similitud coseno.

| Entrada | Similitud coseno | Diferencia absoluta máxima |
| --- | ---: | ---: |
| `search_document: Hola mundo` | 0,9999996423721313 | 0,00018714368343353271 |
| `search_query: ¿qué es un embedding?` | 0,9999994039535522 | 0,00020139385014772415 |

Ambos resultados de referencia tenían 768 dimensiones. Estas dos entradas
demuestran concordancia para los casos probados, no para todas las entradas ni
para otras versiones o configuraciones.

## Relación con el benchmark anterior

En la preparación del primer benchmark se eligió Transformers para Nomic
porque no se había confirmado una ruta fiable con vLLM. No se ha encontrado
evidencia de que se intentara entonces ejecutar Nomic con vLLM ni de un error
que demostrara incompatibilidad. Por tanto, aquella falta de confirmación no
debió presentarse como una incompatibilidad.

La prueba actual no determina qué habría ocurrido con la versión anterior de
vLLM. El [benchmark histórico](../benchmarks/embeddings-expanded-20261202.md)
mantiene sus resultados: Nomic se ejecutó con Transformers, por lo que sus
medidas de tiempo y memoria no describen Nomic con vLLM.

## Limpieza y límites del registro

Se detuvo el servidor y se eliminaron los dos entornos temporales, sus cachés y
los archivos auxiliares de la prueba. El puerto 18073 quedó libre; el 8000
continuó ocupado como al inicio. El listado inspeccionado de la caché original
de Hugging Face, el estado de Git y `pip freeze` del Python del sistema
coincidieron con el registro inicial. No se usó Docker ni se limpió la caché
de pip preexistente.

El proyecto no tenía un entorno virtual identificable en esa comprobación;
por ello, la comparación de paquetes corresponde a `/usr/bin/python3`.
Los logs completos y vectores temporales se eliminaron durante la limpieza;
los resultados anteriores proceden de la salida registrada en la sesión.

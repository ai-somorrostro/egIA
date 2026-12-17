# Preparación de modelos de embeddings

## Modelo seleccionado y limpieza local

Nemotron es el modelo de embeddings seleccionado. Se han retirado de la caché
local los pesos de Harrier, Nomic y F2LLM; las revisiones, instrucciones de
preparación y resultados que siguen se conservan como referencia histórica.

No se eliminan sus entornos compartidos: la fragmentación de Nemotron todavía
usa el tokenizador de Nomic y su entorno `venvs/nomic`; síntesis reutiliza
`venvs/f2llm`; el juez y síntesis reutilizan el servidor llama.cpp, las
bibliotecas CUDA y las herramientas de compilación preparados para Harrier.
También se conservan los archivos de configuración y tokenización de Nomic.
Retirar estos recursos requiere antes migrar sus consumidores.

## Revisiones y procedencia

Revisiones resueltas en Hugging Face el 30-11-2026. El script
[`download.py`](./download.py) descarga únicamente los archivos requeridos y
verifica las huellas SHA-256 de los pesos contra los identificadores LFS
publicados por Hugging Face. Las revisiones son hashes de commit inmutables.

| Candidato | Repositorio y revisión fijada | Licencia declarada | Tamaño/modelo y tratamiento |
| --- | --- | --- | --- |
| Nomic Embed v2 MoE | [`nomic-ai/nomic-embed-text-v2-moe`](https://huggingface.co/nomic-ai/nomic-embed-text-v2-moe/tree/1066b6599d099fbb93dfcb64f9c37a7c9e503e85), `1066b6599d099fbb93dfcb64f9c37a7c9e503e85` | Apache-2.0 | 475 M parámetros, vector de 768 dimensiones, máximo 512 tokens; prefijos `search_query:` y `search_document:`. Su código remoto depende de [`nomic-ai/nomic-bert-2048`](https://huggingface.co/nomic-ai/nomic-bert-2048/tree/7710840340a098cfb869c4f65e87cf2b1b70caca), fijado a `7710840340a098cfb869c4f65e87cf2b1b70caca`. |
| Nemotron 3.5 Embed 8B BF16 | [`nvidia/Nemotron-3.5-Embed-8B-BF16`](https://huggingface.co/nvidia/Nemotron-3.5-Embed-8B-BF16/tree/781e779ee4ca9c2d2a4f38321993556baeab49a1), `781e779ee4ca9c2d2a4f38321993556baeab49a1` | OpenMDW-1.1; el modelo base Ministral declara Apache-2.0 | 8.38 B parámetros, vector de 4096 dimensiones, contexto de 32768 tokens, entrada textual con `query:`/`passage:`. Se usa solo modalidad texto. |
| F2LLM-v2-8B | [`codefuse-ai/F2LLM-v2-8B`](https://huggingface.co/codefuse-ai/F2LLM-v2-8B/tree/2f1beedbb8dca5318a76dce6e33576aff8cc6e98), `2f1beedbb8dca5318a76dce6e33576aff8cc6e98` | Apache-2.0 | Vector de 4096 dimensiones; instrucción de recuperación solo en la consulta (`Instruct: Given a question, retrieve passages that can help answer the question\nQuery: `); los documentos no llevan prefijo. |
| Harrier OSS v1 27B Q6_K corregido | [`IntezraInc/harrier-oss-v1-27b-GGUF`](https://huggingface.co/IntezraInc/harrier-oss-v1-27b-GGUF/tree/848ea1b5d15ec95c1dd8dd1c4368b5cd940f0030), `848ea1b5d15ec95c1dd8dd1c4368b5cd940f0030` | MIT, según el repositorio del modelo base y el repositorio de cuantización | Archivo `harrier-27b-Q6_K.gguf`, 22,166,973,376 bytes; vector de 5376 dimensiones. Es una cuantización corregida: el autor declara que los pesos son idénticos a los de `Abiray/harrier-oss-v1-27b-GGUF` en `b8706d8`; solo corrige metadatos de arquitectura y tokenizador. |

El checkpoint de Nemotron está bajo OpenMDW-1.1, no Apache-2.0. El usuario
confirmó aceptar esos términos para el benchmark local. La licencia OpenMDW
obliga a conservar el acuerdo y los avisos de origen si se redistribuyen
materiales, y contiene una cláusula de terminación relacionada con ciertas
demandas de patentes o copyright. La descarga local no redistribuye los pesos.
Esta nota resume términos; no es asesoramiento legal.

Fuentes principales: [ficha de Nomic](https://huggingface.co/nomic-ai/nomic-embed-text-v2-moe),
[ficha de Nemotron](https://huggingface.co/nvidia/Nemotron-3.5-Embed-8B-BF16),
[ficha de F2LLM](https://huggingface.co/codefuse-ai/F2LLM-v2-8B),
[ficha de Harrier corregido](https://huggingface.co/IntezraInc/harrier-oss-v1-27b-GGUF),
[ficha de Harrier base](https://huggingface.co/microsoft/harrier-oss-v1-27b) y
[licencia OpenMDW-1.1](https://openmdw.ai/license/1-1/).

## Caché y descarga verificada

El anfitrión dispone de Python 3.12.3, `uv` 0.13.10 y una NVIDIA A800 de 40
GiB. Los pesos, entornos y cachés se guardan fuera del árbol git en
`~/.cache/egia-embeddings/`. El script no usa credenciales (`token=False`).

Desde la raíz del repositorio, descargar o verificar solo el modelo seleccionado:

```bash
uv run --no-project --with huggingface_hub python -m evaluation.models.download nemotron
```

Los candidatos históricos siguen disponibles mediante `nomic`, `f2llm` o
`harrier`, pero descargarlos de nuevo revierte la limpieza de sus pesos.
No usar `all` en la operación habitual: vuelve a descargar todos los candidatos.
Puede cambiarse el directorio con
`--cache-dir /ruta/externa`. El comando falla explícitamente si falta un archivo
o si no coincide el SHA-256. No añadas pesos, índices ni tokens al repositorio.

## Preparación del ajuste

`train_nemotron.py` contiene un entrenador para tripletes revisados y
`train_nemotron_synthetic.py` permanece limitado a texto sintético. El
entrenador real se puede validar sin cargar el checkpoint ni usar GPU; el
comando y los artefactos de la muestra están documentados en el
[README del dataset](../dataset/README.md#entrenador-real-todavía-bloqueado).
El ajuste ordinario requiere tripletes marcados `human_approved`, autorización
explícita de GPU, paridad de inferencia confirmada y una elección verificada de
formato de entrada y activación de pooling. Existe una modalidad separada para
un piloto autorizado con etiquetas de IA y paridad limitada al runtime local;
conserva esa procedencia y no autoriza el despliegue. El checkpoint y las
dependencias deben estar instalados localmente; el entrenador no descarga pesos.

La muestra v6 actual continúa como candidata asistida por IA, la paridad con
vLLM servido no está demostrada y no hay test prospectivo independiente. No
presentar validation como evaluación de calidad ni desplegar el checkpoint del
piloto sin resolver esas limitaciones.

## Entornos aislados y versiones verificadas

Se usó Python 3.12.3, `uv` 0.13.10 y entornos separados bajo
`~/.cache/egia-embeddings/venvs/`. Nemotron usa el runtime oficial vLLM; Nomic y
F2LLM usan Transformers; Harrier usa `llama.cpp` con CUDA. No se mezclan las
versiones de Transformers requeridas por vLLM y por los otros modelos.

| Entorno | Versiones verificadas |
| --- | --- |
| `nomic` | PyTorch 2.15.0+cu132, Transformers 4.44.2, `einops` 0.8.2, `safetensors` 0.8.0, Hugging Face Hub 0.36.2 |
| `f2llm` | PyTorch 2.15.0+cu132, Transformers 5.20.0, Accelerate 1.16.0, `safetensors` 0.8.0 |
| `nemotron-vllm` | PyTorch 2.13.0+cu130, vLLM 0.32.0, Transformers 5.19.0 |
| `harrier-build` | CMake 4.4.5, Ninja 1.13.2, `nvidia-cublas-cu12` 12.9.3.13, `nvidia-cuda-runtime-cu12` 12.9.79 |
| `harrier-cuda129-cf` | CUDA NVCC 12.9.86 y CUDA Runtime 12.9.79 |

La A800 reporta controlador 580.178.04/CUDA 13.0. El toolkit CUDA 12.9 se
instaló en un prefijo micromamba aislado, sin cambiar el CUDA global. Las
descargas de pesos y dependencias permanecen fuera del repositorio.

Para recrear los entornos Python:

```bash
set -e
CACHE="$HOME/.cache/egia-embeddings"
uv venv --python 3.12 "$CACHE/venvs/nomic"
uv pip install --python "$CACHE/venvs/nomic/bin/python" \
  "torch==2.15.0" "transformers==4.44.2" "einops==0.8.2" \
  "safetensors==0.8.0" "huggingface-hub==0.36.2"

uv venv --python 3.12 "$CACHE/venvs/f2llm"
uv pip install --python "$CACHE/venvs/f2llm/bin/python" \
  "torch==2.15.0" "transformers==5.20.0" "accelerate==1.16.0" \
  "huggingface-hub==2.5.0" "safetensors==0.8.0"

uv venv --python 3.12 "$CACHE/venvs/nemotron-vllm"
uv pip install --python "$CACHE/venvs/nemotron-vllm/bin/python" \
  "torch==2.13.0" "vllm==0.32.0" "transformers==5.19.0" \
  "huggingface-hub==2.5.0" "safetensors==0.8.0"

uv venv --python 3.12 "$CACHE/venvs/harrier-build"
uv pip install --python "$CACHE/venvs/harrier-build/bin/python" \
  "cmake==4.4.5" "ninja==1.13.2" \
  "nvidia-cublas-cu12==12.9.3.13" "nvidia-cuda-runtime-cu12==12.9.79"
```

La instalación de CUDA NVCC 12.9.86 en el prefijo aislado se hizo con:

```bash
set -e
CACHE="$HOME/.cache/egia-embeddings"
"$CACHE/bin/micromamba" create \
  --prefix "$CACHE/venvs/harrier-cuda129-cf" \
  --channel nvidia --channel conda-forge cuda-nvcc_linux-64=12.9.86
```

En Ubuntu 24.04, la compilación también requiere el encabezado NVML. Se descargó
y extrajo `libnvidia-ml-dev` al caché, sin instalarlo en el sistema:

```bash
set -e
CACHE="$HOME/.cache/egia-embeddings"
mkdir -p "$CACHE/nvml-dev"
cd "$CACHE/nvml-dev"
apt-get download libnvidia-ml-dev=12.0.140~12.0.1-4build4
dpkg-deb -x ./libnvidia-ml-dev_12.0.140~12.0.1-4build4_amd64.deb ./root
```

El primer intento de compilación se detuvo explícitamente al no encontrar
`nvml.h`; con este encabezado aislado se reanudó la compilación.
El enlazado final también necesita `rpath-link` al cuBLAS aislado para resolver
sus dependencias transitivas.

Se fijó `llama.cpp` al commit `aa631e031e8043809cc9e79ad0a1488dcd80c4db`.
Crear el checkout fijado:

```bash
set -e
CACHE="$HOME/.cache/egia-embeddings"
mkdir -p "$CACHE/src"
git clone --filter=blob:none https://github.com/ggml-org/llama.cpp \
  "$CACHE/src/llama.cpp"
git -C "$CACHE/src/llama.cpp" checkout --detach aa631e031e8043809cc9e79ad0a1488dcd80c4db
```

El paquete NVCC aislado no incluye cuBLAS. Tras instalar `nvidia-cublas-cu12`,
enlazar sus cabeceras y bibliotecas en el prefijo CUDA:

```bash
set -e
CACHE="$HOME/.cache/egia-embeddings"
CUDA_PREFIX="$CACHE/venvs/harrier-cuda129-cf"
SITE="$CACHE/venvs/harrier-build/lib/python3.12/site-packages/nvidia"
mkdir -p "$CUDA_PREFIX/targets/x86_64-linux/include" \
  "$CUDA_PREFIX/targets/x86_64-linux/lib"
ln -s "$SITE/cublas/include/cublas_v2.h" \
  "$CUDA_PREFIX/targets/x86_64-linux/include/cublas_v2.h"
ln -s "$SITE/cublas/lib/libcublas.so.12" \
  "$CUDA_PREFIX/targets/x86_64-linux/lib/libcublas.so"
ln -s "$SITE/cublas/lib/libcublasLt.so.12" \
  "$CUDA_PREFIX/targets/x86_64-linux/lib/libcublasLt.so"
```

Desde la raíz del proyecto, configurar y compilar el servidor CUDA para la
arquitectura A800 (80):

```bash
set -e
CACHE="$HOME/.cache/egia-embeddings"
CUDA_PREFIX="$CACHE/venvs/harrier-cuda129-cf"
BUILD="$CACHE/build/llama-cpp-cuda129"
SITE="$CACHE/venvs/harrier-build/lib/python3.12/site-packages/nvidia"
PATH="$CACHE/venvs/harrier-build/bin:$PATH" cmake \
  -S "$CACHE/src/llama.cpp" -B "$BUILD" \
  -DGGML_CUDA=ON -DLLAMA_BUILD_SERVER=ON \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_CUDA_ARCHITECTURES=80 \
  -DCMAKE_CUDA_COMPILER="$CUDA_PREFIX/bin/nvcc" \
  -DCMAKE_CUDA_FLAGS="-I$CACHE/nvml-dev/root/usr/include" \
  -DCMAKE_PREFIX_PATH="$SITE/cublas;$SITE/cuda_runtime" \
  -DCMAKE_EXE_LINKER_FLAGS="-Wl,-rpath-link,$SITE/cublas/lib"
PATH="$CACHE/venvs/harrier-build/bin:$PATH" \
  cmake --build "$BUILD" --target llama-server --parallel 1
```

## Inferencia de humo

En la instalación actual, ejecutar únicamente la prueba de Nemotron:

```bash
CACHE="$HOME/.cache/egia-embeddings"
HF_HOME="$CACHE/huggingface" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  "$CACHE/venvs/nemotron-vllm/bin/python" -m evaluation.models.smoke_nemotron
```

Ejecutarla solo cuando haya capacidad GPU disponible; no detener procesos
ajenos para liberar memoria. Las pruebas históricas de los otros candidatos
requieren restaurar sus pesos antes de ejecutarlas.

Para reproducir las pruebas históricas, restaurar explícitamente los pesos de
cada candidato antes de ejecutar sus comandos desde la raíz del repositorio.
Cada prueba comprueba el formato de entrada y salida, dimensión y
normalización según el candidato:

```bash
CACHE="$HOME/.cache/egia-embeddings"
HF_HOME="$CACHE/huggingface" \
  "$CACHE/venvs/nomic/bin/python" -m evaluation.models.smoke_nomic
HF_HOME="$CACHE/huggingface" \
  "$CACHE/venvs/f2llm/bin/python" -m evaluation.models.smoke_f2llm
HF_HOME="$CACHE/huggingface" \
  "$CACHE/venvs/nemotron-vllm/bin/python" -m evaluation.models.smoke_nemotron
```

Resultados verificados: Nomic produjo `shape=(3, 768)`, longitudes de
`[16, 19, 512]` tokens y normas `[1.0, 1.0, 0.99999994]`; F2LLM produjo
`shape=(2, 4096)` con normas `[1.0, 1.0]`; Nemotron con vLLM produjo
`shape=(2, 4096)` con normas `[1.0, 1.0]`. El proceso de carga de Nemotron
informó 15.74 GiB de VRAM para el modelo.

Para Harrier, iniciar el servidor en una terminal:

```bash
CACHE="$HOME/.cache/egia-embeddings"
CUDA_PREFIX="$CACHE/venvs/harrier-cuda129-cf"
SITE="$CACHE/venvs/harrier-build/lib/python3.12/site-packages/nvidia"
LD_LIBRARY_PATH="$CUDA_PREFIX/targets/x86_64-linux/lib:$SITE/cublas/lib:$SITE/cuda_runtime/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
  "$CACHE/build/llama-cpp-cuda129/bin/llama-server" \
  --model "$CACHE/huggingface/models--IntezraInc--harrier-oss-v1-27b-GGUF/snapshots/848ea1b5d15ec95c1dd8dd1c4368b5cd940f0030/harrier-27b-Q6_K.gguf" \
  --embedding --pooling last --n-gpu-layers 99 \
  --host 127.0.0.1 --port 8080
```

Con el servidor listo, ejecutar en otra terminal:

```bash
python3 -m evaluation.models.smoke_harrier
```

Harrier produjo `shape=(2, 5376)` con normas
`[1.0000000378, 0.9999999772]`. Durante la carga y la inferencia, el servidor
usó 34034 MiB de VRAM y quedaron 6398 MiB libres en la A800. Tras detener el
servidor, `nvidia-smi` registró 0 MiB usados y 40441 MiB libres. El servidor
advierte que no tiene clave API y que CORS permite todos los orígenes; la prueba
lo limita a `127.0.0.1` y lo detiene al terminar.

Las pruebas son de carga y formato de embeddings; no indexan el corpus, no
generan rankings ni ejecutan consultas de evaluación. Nemotron cargó el
checkpoint en vLLM usando FlashAttention 2; FlashInfer no estaba disponible,
pero la inferencia de humo se completó correctamente.
Los scripts propagan errores de carga o conexión y lanzan excepciones si la
forma o normalización no coincide; no registran como éxito una prueba fallida.

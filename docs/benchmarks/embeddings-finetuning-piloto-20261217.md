# Piloto de fine-tuning de embeddings — 17 de diciembre de 2026

## Resumen

Se ejecutó un piloto experimental de Nemotron con tripletes candidatos
generados mediante revisión asistida por IA. En validation, la pérdida
contrastiva bajó de 0,310735 a 0,286235. La muestra es pequeña y los
negativos son fáciles: **el resultado no demuestra una mejora general de
recuperación ni autoriza el despliegue**.

## Datos y particiones

La muestra contiene 100 artículos: 53 asignados a train, 18 a validation,
18 a test y 11 excluidos. El reparto aproxima 60/20/20 sobre los 89 artículos
elegibles, no sobre los tripletes.

Se usaron 96 tripletes candidatos de train y 28 de validation. Los últimos
corresponden a seis consultas y dos eventos candidatos. Posteriormente se
añadieron nueve preguntas para ampliar el benchmark de validation a 15
consultas; no se usaron para entrenar. Las etiquetas no están confirmadas por
una persona; los negativos son candidatos de otros temas. No se usó test
durante el entrenamiento ni en la comparación.

El test reservado es retrospectivo y sus artículos ya se observaron durante
la preparación anterior: no es un test ciego ni prospectivo. Tampoco se han
descartado todos los eventos relacionados o duplicados aproximados entre
particiones. Los detalles están en el
[README del dataset](../../evaluation/dataset/README.md#preparación-y-comprobación-de-la-muestra).

## Configuración

| Parámetro | Valor |
| --- | --- |
| Modelo base | `nvidia/Nemotron-3.5-Embed-8B-BF16` |
| Revisión base | `781e779ee4ca9c2d2a4f38321993556baeab49a1` |
| Épocas / batch | 1 / 1 |
| Tasa de aprendizaje | `1e-5` |
| Temperatura contrastiva | `0.05` |
| Dimensiones | 1024 |
| Longitud máxima | 1024 tokens |
| Semilla | 42 |
| Entrada | Prefijos `query:` y `passage:` |
| Pooling | Media, activación identidad y normalización L2 |

El [entrenador](../../evaluation/models/train_nemotron.py) ajustó dos matrices
del último bloque textual (`q_proj` y `v_proj`) y mantuvo congelado el resto.
El archivo de salida contiene únicamente esas matrices modificadas: no es un
modelo completo ni un adaptador LoRA. Su guardado y carga se comprobaron.
La GPU utilizada fue una NVIDIA A800 de 40 GB; PyTorch informó de un máximo
de 16.406 MiB asignados durante el entrenamiento.

## Resultados en validation

| Medida | Base | Ajustado |
| --- | ---: | ---: |
| Pérdida contrastiva | 0,310735 | 0,286235 |
| Positivo con similitud mayor que el negativo | 25/28 | 26/28 |

La pérdida media de train registrada durante la época fue 0,018127. La
comparación cuenta, para cada triplete, si su positivo supera a su negativo;
no es una evaluación de ranking sobre un corpus.

### Ranking preliminar

La comparación actual usa los mismos 18 artículos y 45 pasajes de validation
para ambos modelos. Las 15 consultas cubren 11 eventos candidatos: las seis
consultas originales se basan en dos eventos con varias coberturas; las nueve
nuevas son preguntas sobre artículos singleton.

Para las consultas originales se excluyó el artículo del que procede el
titular y se ordenaron los otros 17. Para las nueve preguntas nuevas se
incluyeron los 18 artículos: el artículo de origen es el único positivo
candidato conocido. El ranking usa similitud coseno y la puntuación máxima de
los pasajes de cada artículo. El test no se utilizó.

| Métrica, media por consulta | Base | Ajustado |
| --- | ---: | ---: |
| Recall@5 de positivos candidatos conocidos | 0,8889 | 0,9111 |
| Recall@10 de positivos candidatos conocidos | 0,9778 | 0,9778 |
| MRR del primer positivo candidato conocido | 0,9133 | 0,9133 |
| nDCG@10 con juicios candidatos | 0,9148 | 0,9172 |

Hay 23 pares positivos candidatos y 12 negativos candidatos entre los 264
pares consulta–artículo posibles: una cobertura de juicios de 13,26 %. Entre
los resultados top 10 se juzgaron 28 de 150 posiciones en cada modelo. Los
artículos no juzgados conservan su posición, pero no se consideran negativos
confirmados; en nDCG no aportan ganancia conocida. Recall y nDCG solo reflejan
los positivos candidatos conocidos, no todos los artículos relevantes.

Los resultados anteriores de seis consultas se conservan para trazabilidad.
En ese subconjunto, Recall@5 fue 0,7222 frente a 0,7778 y nDCG@10 0,7871
frente a 0,7929. En las nueve preguntas nuevas, ambos modelos situaron el
único positivo conocido en primera posición para cada consulta. Esto aumenta
las medias agregadas, pero no muestra una mejora entre modelos en ese
subconjunto.

La comparación no permite una conclusión fiable de calidad: son dos tipos de
consulta distintos, los juicios son incompletos y no han sido aprobados por
una persona. Es un ranking coseno exacto offline, no el pipeline de
recuperación de producción. Los pasajes incorporan el titular del artículo;
en las nuevas consultas el artículo fuente es el positivo. Ambas condiciones
pueden facilitar la tarea y requieren evaluar específicamente el posible
atajo. Los singleton y sus 11 eventos totales son clasificaciones candidatas,
no independencia verificada.

Se puede repetir con el runtime local preparado y GPU disponible:

```bash
PYTHONPATH=. HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  "$HOME/.cache/egia-embeddings/venvs/nemotron-vllm/bin/python" \
  -m evaluation.benchmark.compare_finetuned \
  --inventory evaluation/results/postgres-candidates-100-20261217.json \
  --review evaluation/results/phase1-review-100-20261217-ai-event-review-partitioned-v6.json \
  --pairs evaluation/results/training-triplets-100-20261217-ai-candidate-v2.json \
  --passages evaluation/results/training-passages-100-20261217-v2.json \
  --extra-queries evaluation/results/validation-extra-queries-v1.json \
  --checkpoint evaluation/results/nemotron-100-v6-ai-experimental-20261217.safetensors \
  --output RUTA_NUEVA.json
```

Antes del ajuste se compararon localmente vLLM y Transformers con tres textos
sintéticos y la misma revisión del checkpoint. Las similitudes coseno
estuvieron entre 0,999950 y 0,999966. El servicio de producción no respondió,
por lo que esta comprobación **no demuestra paridad con el servicio servido**.
Transformers mostró un aviso sobre `apply_yarn_scaling`.

## Artefactos y trazabilidad

Los siguientes archivos son locales, están ignorados por Git y pueden no estar
disponibles en otros entornos:

- [Pesos parciales](../../evaluation/results/nemotron-100-v6-ai-experimental-20261217.safetensors)
- [Métricas de entrenamiento](../../evaluation/results/nemotron-100-v6-ai-experimental-20261217.safetensors.metrics.json)
- [Comparación con el modelo base](../../evaluation/results/nemotron-100-v6-ai-experimental-20261217-validation.json)
- [Ranking comparativo de validation, 15 consultas](../../evaluation/results/nemotron-100-v6-ai-experimental-20261217-ranking-validation-15q.json)
- [Nueve consultas adicionales y evidencia candidata](../../evaluation/results/validation-extra-queries-v1.json)
- [Ranking anterior, seis consultas](../../evaluation/results/nemotron-100-v6-ai-experimental-20261217-ranking-validation.json)
- [Tripletes candidatos](../../evaluation/results/training-triplets-100-20261217-ai-candidate-v2.json)
- [Pasajes](../../evaluation/results/training-passages-100-20261217-v2.json)

SHA-256 de los pesos parciales:
`9d2d5fbda5ae54ef46046f3a5f45485a8735cd28bf5a9ae0a665bd75c18367d8`.
El inventario, los tripletes y los pasajes utilizados también quedan
identificados por hashes en las métricas de entrenamiento.

## Pendiente antes de una decisión de despliegue

- Revisar las etiquetas, los negativos y las posibles fugas entre eventos.
- Comprobar la paridad con el servicio real y resolver el aviso de
  compatibilidad.
- Preparar un test prospectivo independiente y evaluar recuperación frente
  al modelo base sobre el mismo corpus y con juicios adecuados.
- Integrar y verificar los pesos parciales con el checkpoint base antes de
  cualquier prueba de servicio.

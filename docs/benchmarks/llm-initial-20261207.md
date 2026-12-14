# Benchmark de síntesis: resultados parciales

## Publication

Solo se publica este informe Markdown. Los contextos, respuestas, juicios,
logs y scripts citados siguen fuera del repositorio, bajo la ruta local:

```text
/home/anderg1/.copilot/session-state/67c959da-f9f4-4eb8-9564-d558c6118618/files/
```

Las rutas de evidencia indicadas abajo son relativas a esa carpeta, no a este
archivo. No están incluidas en un clon ni permiten una reproducción
autocontenida. Esta comparación precede al
[piloto ampliado](llm-expanded-20261207.md); no deben mezclarse sus métricas.
La preparación se documenta en el
[README de síntesis](../../evaluation/synthesis/README.md).

## Protocolo

- Se congelaron 15 preguntas y sus contextos (`benchmark_contexts.json`), con
  5 fragmentos por consulta, recuperados del índice `egia-articles-chunks`.
- El servicio de embeddings expuso Nemotron 3.5; sus logs declararon
  `pooling_type=MEAN(source=user)`, `max_model_len=8192` y
  `gpu_memory_utilization=0.5`. El índice usa 1024 dimensiones y coseno.
- Se ejecutó cada candidato aisladamente con vLLM 0.34.0, contexto máximo de
  8192 tokens, temperatura 0 y límite de salida de 512 tokens. La latencia es
  por petición, sin el tiempo de arranque; p95 usa rango más próximo.
- La calidad es una puntuación provisional de 1 a 3 en fundamentación,
  cobertura y claridad, emitida por Gemma 3 12B Q6_K sin calibración ni
  referencias gold. No demuestra verdad factual ni soporte de cada cita.

## Resultados

| Candidato | Calidad: fundamentación / cobertura / claridad | Latencia media / p95 | Pesos | KV 0.9 | KV 0.4 | Encaje en 0.4 |
|---|---|---|---|---|---|---|
| SmolLM2-360M BF16 | 1,73 / 1,73 / 2,07 | 1,08 / 1,46 s | 0,68 GiB | 34,57 GiB; 892.928 tokens | 14,82 GiB; 375.168 tokens | Sí, arrancó con 8192 tokens |
| Qwen2.5-1.5B Q6_K GGUF | 2,13 / 2,13 / 2,80 | 1,83 / 3,38 s | 2,04 GiB | 32,70 GiB; 1.200.128 tokens | 12,96 GiB; 458.752 tokens | Sí, arrancó con 8192 tokens |
| Granite-4.2-8B BF16 | 1,73 / 2,07 / 3,00 | 7,32 / 8,28 s | 16,42 GiB | 18,20 GiB; 114.688 tokens | Sin caché disponible | No cabe en 0.4 con esta configuración |
| Nemotron-3.5-Bolt-E4B Q4_K_M GGUF | No evaluado | No disponible | No disponible | No disponible | No disponible | Indeterminado: fallo de compatibilidad |

Las cifras de pesos y caché provienen de los logs de arranque. Granite informó
`Available KV cache memory: -1.55 GiB` y falló porque no había memoria para
bloques de caché. Los ensayos de 0.4 se hicieron sin el embedding: no prueban
el funcionamiento concurrente de ambos servicios.

Cada uno de los tres candidatos que arrancaron recibió las 15 preguntas y
obtuvo 15 juicios válidos. La generación alcanzó el límite de salida en 11
respuestas de SmolLM2, 2 de Qwen y 12 de Granite; por ello las puntuaciones y
latencias deben interpretarse con cautela. No hay un ganador certificado.

Bolt no llegó a cargar los pesos. Tras preparar el procesador y extraer la
configuración textual original, el plugin `vllm-gguf-plugin` 0.0.5 rechazó
`gemma4_text`. Los fallos no demuestran que Bolt no quepa en memoria.

## Evidencia

- Resultados, respuestas, juicios y logs iniciales: `candidate-results-77740c83/`.
- Último intento de Bolt y logs: `candidate-results-481f7f3e/`.
- Ejecutor auxiliar: `run_candidates.py`.
- Juez provisional: `judge_candidates.py`.
- Manifiesto de tokenizadores públicos: `tokenizer_manifest.json`.

Al finalizar, el contenedor de embeddings estaba `healthy`, el endpoint de
salud respondió HTTP 200 y `nvidia-smi` registró 17123 MiB de GPU ocupados.

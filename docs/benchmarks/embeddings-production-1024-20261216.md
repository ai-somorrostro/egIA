# Línea base offline de embeddings a 1024 dimensiones

## Alcance

Se evaluó Nemotron servido localmente con el cliente de producción: prefijos
`passage:` y `query:`, truncamiento a 1024 dimensiones y normalización L2.
Se aplicaron `clean_markdown_body` y los valores predeterminados del chunker
de producción a los Markdown de la instantánea, y se calculó coseno exacto,
agregado por máximo de los fragmentos de cada artículo.

- Instantánea: `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`.
- Corpus: 103 artículos y 404 fragmentos; 15 consultas, de las cuales 10
  pertenecen a evaluación.
- Juicios: matriz AI-only completa, 1030 pares de evaluación y 49 relevantes
  según el juez. No se usaron las anotaciones humanas parciales para calcular
  estas métricas.
- Resultados completos: `evaluation/results/production-1024-20261216.json`.
  Es un archivo local ignorado por Git y puede no estar presente en otro clon.

## Resultados de similitud

Promedio macro sobre las consultas de evaluación con al menos un artículo
relevante según el juez:

| Métrica | Resultado |
| --- | ---: |
| Recall@5 | 0,7737 |
| Recall@10 | 0,8399 |
| MRR | 1,0000 |
| nDCG@10 | 0,8900 |

El MRR indica que, en esta muestra, el primer resultado de cada consulta era
relevante según el juez automático. No demuestra que todos los artículos
relevantes se recuperen ni que el juicio automático sea correcto.

## Limitaciones

- Es una medición offline de similitud, no del retrieval de extremo a extremo:
  no se ejecutaron Elasticsearch HNSW, el umbral, el filtro léxico ni la
  selección por diversidad de medios.
- Los Markdown se limpiaron directamente; no se reprodujeron el Parquet real,
  las exclusiones de ingesta ni la separación de entradas de directos.
- No se verificaron la revisión exacta del modelo servido ni todos los ajustes
  de su runtime. Las etiquetas son automáticas y la muestra de evaluación es
  pequeña. La [auditoría humana](../../evaluation/dataset/pilot-judge-audit.md)
  no convierte la matriz completa en gold humano.
- Se han localizado falsos positivos evidentes en la matriz: una noticia sobre
  incendios en Huelva y Huesca figura como relevante para el
  [temporal gallego](../../evaluation/dataset/judgments-ai.json#L16019) y para
  el [veredicto de Dana Leonte](../../evaluation/dataset/judgments-ai.json#L31347).
  Estas cifras no son una medida fiable de calidad real sin depurar los juicios.
- No es una comparación controlada con el
  [benchmark histórico](embeddings-expanded-20261202.md): cambian las
  dimensiones, el formato de entrada y la fragmentación, además de no haberse
  verificado la identidad de la revisión servida.

Para repetir el ensayo, consulta el [README del benchmark](../../evaluation/benchmark/README.md).

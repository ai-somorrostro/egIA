# Auditoría piloto del juez LLM

## Alcance

Se compararon las etiquetas de relevancia de [30 pares revisados](pilot-review.json)
con los juicios existentes de [Qwen3-8B](judgments-ai.json), para la misma
instantánea. La muestra contiene tres pares por consulta de evaluación. La
[clave de selección](pilot-review-manifest.json) conserva las correspondencias
y no debe mostrarse antes de una revisión ciega.

## Resultado

| Revisión humana | Juez relevante | Juez no relevante |
| --- | ---: | ---: |
| Relevante | 10 | 0 |
| No relevante | 0 | 20 |

El acuerdo observado es 30/30. Antes de las dos correcciones solicitadas por
el revisor, era 28/30. Las correcciones de Q03-C002 y Q05-C002 se realizaron
después de que el asistente señalase las discrepancias con el juez; por tanto,
el resultado final no constituye una comparación totalmente independiente.

## Limitaciones

- La muestra es pequeña y no aleatoria: se seleccionaron por consulta un
  positivo y un negativo según el juez dentro del pool y otro negativo fuera
  de él, priorizando sus posiciones en los rankings. No permite estimar la
  precisión general del juez ni sustituye un conjunto gold completo.
- Q01-C001 conserva la etiqueta relevante por decisión del revisor, aunque
  tanto el revisor como el juez pueden haber pasado por alto que el artículo
  es anterior al desalojo exigido por la rúbrica. El acuerdo no demuestra que
  ese juicio sea correcto.
- El asistente normalizó enfoques y completó o corrigió citas y justificaciones
  sin cambiar las etiquetas de relevancia. La procedencia de esos cambios
  figura en el propio [paquete](pilot-review.json); no son nuevas anotaciones
  independientes de la persona revisora.
- Esta auditoría mide acuerdo de relevancia por pareja, no la calidad de
  búsqueda. Las métricas existentes de embeddings siguen siendo
  [AI-only provisionales](../../docs/benchmarks/embeddings-expanded-20261202.md).

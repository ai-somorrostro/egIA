# Comparación ampliada de SmolLM2 y Qwen2.5

## Publication

Solo se publica este informe Markdown. La evidencia y los auxiliares siguen
fuera del repositorio, bajo la ruta local:

```text
/home/anderg1/.copilot/session-state/67c959da-f9f4-4eb8-9564-d558c6118618/files/
```

`extended_contexts.json` está en esa carpeta; los JSON, logs y protocolos
mencionados al final están en su subcarpeta `extended-run-20261207a/`.
Estas rutas no son compartidas ni están incluidas en un clon. El informe no
constituye por sí solo una reproducción autocontenida.

La [comparación inicial](llm-initial-20261207.md) usó recuperación real;
este piloto ampliado usa evidencia controlada. Los
[resultados ampliados de embeddings](embeddings-expanded-20261202.md) son
otra evaluación. La preparación y el alcance pendiente se documentan en el
[README de síntesis](../../evaluation/synthesis/README.md).

## Alcance

Piloto local con 44 casos controlados: 24 originales y 20 variantes emparejadas
con contexto vacío. Se mantienen las particiones originales por acontecimiento:
16 casos de calibración y 28 de evaluación. En evaluación hay 10 acontecimientos;
las variantes comparten preguntas y no son observaciones independientes. Las
referencias originales tienen revisión automática de Gemma, no humana; las
variantes nuevas no tienen revisión independiente.

Ambos modelos recibieron los mismos casos y la misma instrucción: responder en
español con la evidencia, citar los identificadores entre corchetes y reconocer
sus límites. Los detalles, las preguntas, los pasajes y las referencias están en
`extended_contexts.json`, separados de las respuestas.
Temperatura 0, semilla 42, contexto máximo 8192, salida máxima 512 tokens.
Una petición de calentamiento queda excluida de las latencias.

## Funcionamiento y medidas mecánicas

| Medida | SmolLM2-360M BF16 | Qwen2.5-1.5B Q6_K GGUF |
|---|---:|---:|
| Respuestas generadas, todos los casos | 44/44 | 44/44 |
| Latencia media / p95, todos los casos | 0,39 / 1,19 s | 0,36 / 0,70 s |
| Respuestas cortadas por límite, evaluación | 6/28 | 0/28 |
| Respuestas con cita formal `[P-…]`, evaluación | 0/28 | 0/28 |

La detección mecánica busca el patrón `[P-identificador]`; una mención a un
pasaje sin corchetes no cuenta como cita en esta medida. El campo
`nonexistent_citation_ids` de los juicios guardados **no es fiable**: confundió
listas JSON repetidas por Smol con citas. La detección no verifica si un
pasaje respalda una afirmación. El p95 es por rango más próximo. Estas latencias son
para estos contextos controlados y no se deben comparar directamente con las
del benchmark anterior, que usó otros contextos y 0.9 de utilización.

Los dos modelos arrancaron con `gpu_memory_utilization=0.4` y generaron mientras
el embedding estaba activo; su contenedor siguió sano durante y después.
Los logs declararon 14,82 GiB de caché KV para Smol y 12,96 GiB para Qwen.
Es una prueba secuencial de coexistencia y una petición a la vez, no una prueba
de carga ni una garantía para cualquier configuración de producción.

## Abstención y fidelidad

En los 14 casos de evaluación con contexto vacío (12 preguntas diferentes),
Qwen indicó explícitamente en todos que no disponía de información o no podía
responder. Algunas respuestas también especularon sin respaldo sobre que la
pregunta podía ser ficticia o incorrecta. Smol repitió la pregunta sin contestar
en 9 de esos 14 casos; otras respuestas incluyeron contenido sin evidencia.
No se debe interpretar el reconocimiento de falta de información como garantía
de abstención correcta ante pasajes engañosos o parcialmente relevantes.

Ejemplos comprobados contra los pasajes:

- **Qwen, evidencia parcial:** dio las cifras del desalojo pero no advirtió que
  faltaba el uso previsto de la plaza.
- **Qwen, veredicto:** afirmó que Dana Leonte fue declarada culpable; el pasaje
  dice que fue declarado culpable su novio. Es un error grave de atribución.
- **Qwen, temporal:** respondió con 3.525 llamadas en lugar de las 220
  incidencias del martes solicitadas.
- **Smol, evidencia irrelevante:** reprodujo y alteró el contenido del pasaje en
  vez de reconocer que no respondía a la pregunta.

Estos ejemplos no constituyen una tasa exhaustiva de alucinación.

## Jueces y límites

El juez estructurado solo produjo 3 controles válidos de 10; uno de los 3
además discrepó en hechos y atribución. Se interrumpió al observar los fallos;
sus intentos quedan conservados. Una rúbrica simplificada produjo 10 controles
con formato válido, pero solo coincidió en todos los campos evaluados en 5 de
ellos; falló, entre otras cosas, en abstención y citas. Los controles son
sintéticos y sus etiquetas tampoco cuentan con revisión independiente.

Por tanto **no se publican las tasas de alucinación, abstención o soporte
calculadas por esos jueces como métricas fiables**. Los juicios simplificados y
los intentos estructurados quedan disponibles para auditoría, no como
certificación. También hay dependencia porque Gemma revisó las referencias y
evaluó las respuestas. Falta revisión humana independiente, ampliar los
acontecimientos y validar el juez antes de usarlo para seleccionar producción.

## Conclusión

Qwen es el candidato más prometedor de los dos: respondió sin truncamiento a los
28 casos de evaluación y reconoció la ausencia de información en los contextos
vacíos. Sin embargo, cometió errores graves de atribución y de lectura, no
siempre advirtió evidencia parcial y no siguió el formato de citas requerido.
**No está validado para producción.** Smol mostró más respuestas truncadas y
con frecuencia simplemente repitió la pregunta.

Los resultados y logs de ambos modelos están en los archivos externos
`smollm2.json`, `qwen25.json`, `smollm2.log` y `qwen25.log`. El protocolo del
juez simplificado está en `simple-judge-protocol.json`, dentro de la misma
subcarpeta de evidencia.

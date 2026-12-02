# Cobertura del conjunto de referencia

## Instantánea y juicios

La instantánea elegible es
`sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`.
Las revisiones anteriores conservan la procedencia de la instantánea original
`sha256:f467409c671254ba32654fd86a2194e95e515cc2368552c717710a7cc95686ab`.
La instantánea contiene 103 artículos elegibles únicos. El catálogo ampliado
contiene 15 consultas sobre 15 acontecimientos independientes: cinco consultas
de calibración y diez de evaluación, sin acontecimientos compartidos entre
particiones. Las consultas incluyen una rúbrica de relevancia o respuesta
esperada derivada de los artículos fuente.

`judgments.json` se conserva como conjunto histórico de las cuatro consultas
anteriores y sus tres enfoques: su matriz contiene 412 pares consulta-artículo,
10 revisados por una persona y 402 revisados por IA; no quedan pares sin revisar
en esa matriz histórica. Estos juicios no cubren las 11 consultas añadidas y no
se usarán como matriz AI-only de la nueva evaluación. Los juicios de IA no
equivalen a etiquetas gold humanas.

| Consulta | Relevantes humanos | No relevantes humanos | Relevantes por IA | No relevantes por IA | Sin revisar |
| --- | ---: | ---: | ---: | ---: | ---: |
| `perfil-votante-vox-cis-29n` | 1 | 3 | 0 | 99 | 0 |
| `desalojo-acampada-plaza-catalunya` | 2 | 4 | 1 | 96 | 0 |
| `final-copa-del-rey-2026` | 0 | 0 | 0 | 103 | 0 |
| `acampada-26s-barrios-es-gl` | 0 | 0 | 5 | 98 | 0 |

## Matriz AI-only ampliada

`judgments-ai.json` contiene la matriz independiente de las 15 consultas y los
103 artículos elegibles: 1.545 de 1.545 parejas revisadas automáticamente, sin
etiquetas humanas ni parejas pendientes. El juez identificable es
`Qwen/Qwen3-8B-GGUF` Q6_K, revisión
`6cfbfc7d8ab95bf485c79fcc40be60930d5b4c8c`; usa el prompt
`fulltext-review-v5`, esquema `paragraph-evidence-v3` y runtime local
`llama.cpp@aa631e031e8043809cc9e79ad0a1488dcd80c4db`. Las 55 decisiones
relevantes y 1.490 no relevantes son juicios automáticos, no etiquetas gold
humanas. La carga del benchmark verificó la instantánea, la procedencia y los
extractos literales contra los artículos fuente.

| Consulta | Partición | Relevantes por IA | No relevantes por IA | Revisados |
| --- | --- | ---: | ---: | ---: |
| `perfil-votante-vox-cis-29n` | calibration | 2 | 101 | 103 |
| `desalojo-acampada-plaza-catalunya` | evaluation | 11 | 92 | 103 |
| `final-copa-del-rey-2026` | calibration | 0 | 103 | 103 |
| `acampada-26s-barrios-es-gl` | evaluation | 18 | 85 | 103 |
| `dialogo-vivienda-portugal-noviembre-2026` | calibration | 1 | 102 | 103 |
| `subida-salarial-empleados-publicos-2027` | calibration | 2 | 101 | 103 |
| `nueva-ley-incendios-galicia-2026` | calibration | 1 | 102 | 103 |
| `incidencias-temporal-galicia-noviembre-2026` | evaluation | 3 | 100 | 103 |
| `tormentas-guarda-rosal-noviembre-2026` | evaluation | 1 | 102 | 103 |
| `inundacion-garaje-santiago-noviembre-2026` | evaluation | 1 | 102 | 103 |
| `veredicto-dana-leonte-noviembre-2026` | evaluation | 4 | 99 | 103 |
| `incendio-vivienda-berriozar-noviembre-2026` | evaluation | 1 | 102 | 103 |
| `incendio-formentor-noviembre-2026` | evaluation | 3 | 100 | 103 |
| `investigacion-incendios-casas-don-pedro-2026` | evaluation | 6 | 97 | 103 |
| `ataque-ruso-kiev-noviembre-2026` | evaluation | 1 | 102 | 103 |

## Revisión de propuestas

`proposals.json` contiene 206 parejas elegibles para las dos consultas nuevas,
todas con registros `ai_review`. Cada pareja conserva la propuesta inicial y
una revisión de IA separada con relevancia, enfoque, evidencia, razonamiento y
procedencia. Se excluyeron dos recortes de EITB que solo contienen vídeo;
`excluded-records.json` conserva las cuatro propuestas y los ocho juicios
anteriores correspondientes, incluidas dos revisiones de IA que no se cuentan
entre los elegibles. La exclusión no modificó los originales.

`additional-reviews.json` conserva 196 revisiones adicionales de parejas sin
propuesta previa, realizadas sobre los 103 artículos para las dos consultas
anteriores; sus juicios y procedencia se registran como `ai_reviewed`. La
revisión de IA identificó como parcialmente relevante un artículo previo al
desalojo que recoge la petición de los comerciantes de preparar la plaza para
Navidad; no indica cuántas personas o tiendas fueron desalojadas ni acredita un
plan municipal aprobado.

La consulta de la Copa tiene 103 artículos marcados como no relevantes por IA;
la consulta de la Acampada 26-S tiene cinco marcados como relevantes y 98 como
no relevantes. Los 208 extractos de los juicios elegibles coinciden literalmente
con sus archivos fuente. Se corrigieron citas y razonamientos que no correspondían
a su consulta; los juicios de IA no sustituyen etiquetas gold humanas.

El recorte excluido «El candidato del PSE-EE José Ignacio Asensio, entrevistado
en Egun On» ya no está disponible. Con autorización, la exclusión conserva sus
metadatos históricos y el manifiesto indica `source_missing`; sus bytes no
pueden verificarse de nuevo. La instantánea elegible se regenera de forma
reproducible y la instantánea original se reconstruye usando esos metadatos.
La Copa queda identificada como «sin respuesta según la revisión automática»,
no como ausencia confirmada por una persona.

La procedencia de las revisiones indica que la versión del modelo no estaba
expuesta en los metadatos de la sesión. Las instrucciones y el identificador de
la instantánea de cada lote se conservan junto a las revisiones.

## Particiones por acontecimiento

| Partición | Acontecimientos |
| --- | --- |
| `calibration` | Elecciones generales del 29N; final de la Copa del Rey; diálogo sobre vivienda en Portugal; subida salarial del empleo público; nueva ley gallega contra incendios |
| `evaluation` | Desalojo de la acampada en plaza Catalunya; traslado de la Acampada 26-S; temporal en Galicia; tormentas en A Guarda y O Rosal; inundación de un garaje en Santiago; veredicto del caso Dana Leonte; incendio en Berriozar; incendio de Formentor; investigación de incendios en Casas de Don Pedro; ataque ruso contra Kyiv |

Cada acontecimiento pertenece a una sola partición; las consultas heredan la
partición de su acontecimiento. La validación comprueba los mínimos de consultas
y particiones, las guías de relevancia y que los identificadores de
acontecimientos de calibración y evaluación sean disjuntos.

## Distribución de los juicios humanos revisados

| Fuente | Relevantes | No relevantes | Revisados |
| --- | ---: | ---: | ---: |
| 20minutos | 2 | 3 | 5 |
| antena3 | 0 | 3 | 3 |
| diario_publico | 0 | 1 | 1 |
| eitb | 1 | 0 | 1 |

## Limitaciones

Solo 10 de los 412 pares históricos tienen juicios humanos. Los juicios de IA
se informan por separado y no deben presentarse como gold humano. Los informes
históricos corresponden al conjunto de cuatro consultas; la matriz nueva amplía
el conjunto, pero la cobertura completa no garantiza que las etiquetas sean
correctas ni que 15 consultas representen por sí solas el uso real. Las métricas
deben indicar su cobertura y procedencia.

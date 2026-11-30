# Cobertura del conjunto de referencia

## Instantánea y juicios

La instantánea elegible es
`sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`.
Las revisiones anteriores conservan la procedencia de la instantánea original
`sha256:f467409c671254ba32654fd86a2194e95e515cc2368552c717710a7cc95686ab`.
El conjunto contiene 103 artículos elegibles únicos, cuatro acontecimientos,
cuatro consultas y tres enfoques. La matriz explícita contiene 412 pares
consulta-artículo: 10 revisados por una persona y 402 revisados por IA; no quedan
pares sin revisar. Los juicios de IA no equivalen a etiquetas gold humanas.

| Consulta | Relevantes humanos | No relevantes humanos | Relevantes por IA | No relevantes por IA | Sin revisar |
| --- | ---: | ---: | ---: | ---: | ---: |
| `perfil-votante-vox-cis-29n` | 1 | 3 | 0 | 99 | 0 |
| `desalojo-acampada-plaza-catalunya` | 2 | 4 | 1 | 96 | 0 |
| `final-copa-del-rey-2026` | 0 | 0 | 0 | 103 | 0 |
| `acampada-26s-barrios-es-gl` | 0 | 0 | 5 | 98 | 0 |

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
| `calibration` | Elecciones generales del 29N de 2026; final de la Copa del Rey de fútbol de 2026 |
| `evaluation` | Desalojo de la acampada por la vivienda en la plaza de Catalunya; traslado de la Acampada 26-S a los barrios |

Cada acontecimiento pertenece a una sola partición; las consultas heredan la
partición de su acontecimiento. La verificación comprueba que los identificadores
de acontecimientos de calibración y evaluación son disjuntos.

## Distribución de los juicios humanos revisados

| Fuente | Relevantes | No relevantes | Revisados |
| --- | ---: | ---: | ---: |
| 20minutos | 2 | 3 | 5 |
| antena3 | 0 | 3 | 3 |
| diario_publico | 0 | 1 | 1 |
| eitb | 1 | 0 | 1 |

## Limitaciones

Solo 10 de los 412 pares tienen juicios humanos. Los juicios de IA se informan
por separado y no deben presentarse como gold humano. La cobertura completa de
pares no garantiza que las etiquetas sean correctas ni que cuatro consultas
representen el uso real. Las métricas deben indicar su cobertura y procedencia;
el benchmark todavía no se ha implementado ni ejecutado.

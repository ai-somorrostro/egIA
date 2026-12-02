# evaluacion-embeddings-noticias Specification

## Purpose

Permitir una comparación reproducible de modelos de embeddings para recuperar noticias del corpus de egIA y contrastar la actualidad y variedad de su cobertura.

## Requirements

### Requirement: Instantánea identificable del corpus
El benchmark SHALL utilizar una instantánea identificable de artículos del repositorio y registrar identificadores, fuentes y huellas de contenido. Los duplicados exactos SHALL contar como un único artículo sin modificar los originales.

#### Scenario: Recorte que solo contiene vídeo
- **WHEN** se confirma que un recorte solo contiene vídeo y carece de contenido periodístico textual
- **THEN** se excluye de la instantánea evaluable y sus parejas de juicio, conservando el original y un registro reproducible de la exclusión, salvo la excepción histórica siguiente

#### Scenario: Recorte excluido históricamente ausente
- **WHEN** se regenera la instantánea con el recorte excluido de Asensio ya ausente y su eliminación aceptada
- **THEN** se conservan sus metadatos históricos y la procedencia previa, se señala su ausencia y no se afirma haber verificado de nuevo sus bytes

#### Scenario: Artículo con vídeo y texto periodístico
- **WHEN** un artículo incluye vídeo y contenido periodístico textual
- **THEN** el vídeo no es motivo por sí solo para excluir el artículo

#### Scenario: Archivo duplicado
- **WHEN** dos archivos de la instantánea tienen contenido idéntico
- **THEN** el manifiesto conserva sus rutas de origen y los trata como un único artículo evaluable

#### Scenario: Cambio posterior del corpus
- **WHEN** se añaden o modifican artículos después de crear la instantánea
- **THEN** la ejecución anterior sigue identificando exactamente el corpus con el que se realizó

### Requirement: Conjunto de referencia revisado
El conjunto de referencia SHALL vincular cada consulta con juicios por artículo y distinguir `human_reviewed`, `ai_reviewed` y `unreviewed`. Todo juicio automatizado SHALL basarse en el texto completo del artículo y conservar evidencia, razonamiento y procedencia reproducible; nunca SHALL presentarse como revisado por una persona ni como gold humano. Las métricas SHALL identificar el método y la cobertura de revisión.

#### Scenario: Distintos enfoques del mismo acontecimiento
- **WHEN** varios artículos cubren el acontecimiento buscado desde enfoques diferentes
- **THEN** los juicios pueden marcar cada uno como relevante y conservar sus enfoques

#### Scenario: Noticia parecida pero no relacionada
- **WHEN** un artículo trata un tema similar pero corresponde a otro acontecimiento
- **THEN** el juicio identifica que no es relevante para esa consulta

#### Scenario: Revisión automática completa
- **WHEN** el revisor de IA examina el artículo fuente completo
- **THEN** un registro `ai_review` separado conserva relevancia final, enfoques, evidencia, razonamiento y procedencia, sin usar salidas de los modelos de embeddings como evidencia

#### Scenario: Consulta sin respuesta según la revisión automática
- **WHEN** todos los pares de una consulta con artículos de la instantánea evaluable tienen estado `ai_reviewed` y relevancia no relevante
- **THEN** se identifica como «sin respuesta según la revisión automática», no como ausencia confirmada por una persona o demostrada objetivamente

#### Scenario: Revisión pendiente
- **WHEN** una propuesta no tiene una revisión automática completa
- **THEN** permanece `unreviewed` y fuera de las métricas de juicios revisados

### Requirement: Procedencia y calidad de fechas
El benchmark SHALL registrar fecha editorial de actualización y publicación cuando sean verificables, junto con su procedencia y precisión. La fecha usada para ordenación SHALL ser la actualización y, si falta, la publicación; no SHALL sustituirse por la fecha de captura.

#### Scenario: Fechas editoriales disponibles
- **WHEN** un artículo tiene una fecha de actualización verificable y otra de publicación
- **THEN** se usa la actualización para su recencia y se conserva la procedencia de ambas

#### Scenario: Fecha desconocida
- **WHEN** no se puede verificar ninguna de las dos fechas editoriales
- **THEN** el artículo permanece con fecha desconocida y se ordena después de los relevantes con fecha conocida

### Requirement: Comparación de candidatos
El benchmark SHALL evaluar los cuatro modelos seleccionados sobre la misma instantánea y los mismos juicios, respetando su formato de entrada y sus límites. SHALL registrar versión, precisión, configuración de inferencia y tratamiento del texto.

#### Scenario: Diferentes límites de contexto
- **WHEN** el contenido de un artículo excede el límite de un modelo
- **THEN** la evaluación procesa sus fragmentos conforme a una política documentada y agrega sus puntuaciones al nivel de artículo

#### Scenario: Modelo no ejecutable
- **WHEN** un modelo no se puede cargar o ejecutar
- **THEN** el informe identifica el fallo y no presenta métricas inexistentes como un resultado válido

### Requirement: Evaluación separada de recuperación y ordenación
El benchmark SHALL medir por separado la recuperación semántica y la lista final tras aplicar una política común de recencia y diversidad. Los resultados SHALL indicar qué artículos se recuperaron antes y después de la ordenación.

#### Scenario: Artículo más reciente no recuperado
- **WHEN** el artículo relevante más reciente no aparece en los candidatos recuperados
- **THEN** la evaluación registra la pérdida sin atribuir a la ordenación la capacidad de recuperarlo

### Requirement: Ordenación por actualidad y variedad
Entre los candidatos considerados relevantes, la lista final SHALL situar primero el artículo con fecha editorial más reciente y favorecer después la variedad de enfoques. Los desempates SHALL ser deterministas y las fechas desconocidas SHALL quedar después de las conocidas.

#### Scenario: Cobertura con distintos enfoques
- **WHEN** existen candidatos relevantes con fechas conocidas y diferentes enfoques
- **THEN** el más reciente ocupa el primer puesto y la selección posterior favorece enfoques diversos

#### Scenario: Fechas equivalentes o imprecisas
- **WHEN** dos candidatos no pueden distinguirse por su precisión temporal disponible
- **THEN** se aplica el desempate documentado sin inventar horas

### Requirement: Informe comparable y reproducible
El informe SHALL incluir métricas de recuperación, actualidad, diversidad, ausencia de resultados y recursos, además de configuración, instantánea, limitaciones y resultados por consulta. SHALL distinguir resultados medidos de estimaciones o datos publicados por terceros.

#### Scenario: Ejecución completa
- **WHEN** se completa una ejecución con los modelos disponibles
- **THEN** el informe muestra las métricas por modelo y los datos necesarios para reproducirla

#### Scenario: Ejecución parcial
- **WHEN** al menos un modelo falla o faltan juicios necesarios
- **THEN** el informe señala la cobertura y las limitaciones sin declarar una comparación completa

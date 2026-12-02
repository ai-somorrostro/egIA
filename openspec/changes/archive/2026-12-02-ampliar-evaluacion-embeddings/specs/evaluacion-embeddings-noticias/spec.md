# Spec Delta

## ADDED Requirements

### Requirement: Consultas ampliadas y partición por acontecimiento
El benchmark SHALL contener al menos 15 consultas, con un mínimo de cinco en calibración y diez en evaluación. SHALL asignar cada acontecimiento a una sola partición y calcular los umbrales únicamente con juicios de calibración.

#### Scenario: Mínimo de consultas cubierto
- **WHEN** se prepara una instantánea del benchmark
- **THEN** contiene al menos 15 consultas, con al menos cinco de calibración y diez de evaluación

#### Scenario: Consultas del mismo acontecimiento
- **WHEN** varias consultas pertenecen al mismo acontecimiento
- **THEN** todas heredan la partición de ese acontecimiento y ninguna partición comparte su identificador de acontecimiento

#### Scenario: Calibración aislada
- **WHEN** se calcula el umbral de un modelo
- **THEN** solo se usan juicios AI-only de acontecimientos de calibración y las etiquetas de evaluación no influyen en el umbral

### Requirement: Matriz automática exclusiva y preservación de juicios humanos
El benchmark SHALL usar una matriz AI-only independiente, con un juicio automático por cada pareja consulta-artículo elegible. SHALL conservar sin sobrescribir los juicios humanos existentes y excluirlos de las métricas AI-only.

#### Scenario: Juicio automático de cada pareja elegible
- **WHEN** se prepara el conjunto AI-only para una instantánea
- **THEN** cada pareja consulta-artículo elegible tiene un juicio automático basado en el texto completo del artículo, o permanece explícitamente sin revisar y fuera de las métricas

#### Scenario: Juicio humano existente
- **WHEN** una pareja ya tiene un juicio humano en el conjunto histórico
- **THEN** el juicio AI-only se guarda por separado y el juicio humano original permanece sin cambios

#### Scenario: Revisión automática completa
- **WHEN** el juez automático evalúa un artículo para una consulta
- **THEN** conserva relevancia, enfoques, evidencia textual, razonamiento y procedencia del juez sin recibir puntuaciones ni posiciones de los modelos de embeddings

#### Scenario: Consulta sin respuesta según revisión automática
- **WHEN** todas las parejas elegibles de una consulta están revisadas automáticamente como no relevantes
- **THEN** el informe la identifica como «sin respuesta según la revisión automática», no como ausencia confirmada por una persona

#### Scenario: Revisión pendiente
- **WHEN** una pareja no tiene un juicio automático completo
- **THEN** permanece sin revisar, no se interpreta como negativa y no participa en las métricas AI-only

### Requirement: Procedencia y cobertura del juez automático
Cada juicio AI-only SHALL registrar la versión identificable del juez y de sus instrucciones, la instantánea, la pareja evaluada y la evidencia que sustenta la decisión. El juez SHALL ejecutarse localmente y el texto de los artículos no SHALL enviarse a servicios externos. Los resultados SHALL identificarse como automáticos y no como gold humano.

#### Scenario: Juicio reproducible
- **WHEN** se registra un juicio automático
- **THEN** su procedencia permite identificar la versión del modelo juez, el hash de las instrucciones, la instantánea y la evidencia textual

#### Scenario: Cobertura incompleta
- **WHEN** faltan juicios automáticos para parejas elegibles
- **THEN** el informe muestra la cobertura y no presenta el conjunto como una matriz AI-only completa

#### Scenario: Juez local
- **WHEN** el juez procesa el texto de un artículo
- **THEN** la inferencia se realiza localmente y el texto no se transmite a un proveedor externo

## MODIFIED Requirements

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

#### Scenario: Juicios humanos conservados aparte
- **WHEN** se genera la matriz AI-only para una pareja que tiene un juicio humano histórico
- **THEN** el registro humano se conserva en su conjunto separado y las métricas AI-only usan únicamente el juicio automático

### Requirement: Comparación de candidatos
El benchmark SHALL evaluar los cuatro modelos seleccionados sobre la misma instantánea, consultas y matriz AI-only, respetando su formato de entrada y sus límites. SHALL registrar versión, precisión, configuración de inferencia y tratamiento del texto.

#### Scenario: Diferentes límites de contexto
- **WHEN** el contenido de un artículo excede el límite de un modelo
- **THEN** la evaluación procesa sus fragmentos conforme a una política documentada y agrega sus puntuaciones al nivel de artículo

#### Scenario: Modelo no ejecutable
- **WHEN** un modelo no se puede cargar o ejecutar
- **THEN** el informe identifica el fallo y no presenta métricas inexistentes como un resultado válido

### Requirement: Informe comparable y reproducible
El informe SHALL incluir métricas de recuperación, actualidad, diversidad, ausencia de resultados y recursos, además de consultas y acontecimientos por partición, versión del juez, instantánea, cobertura, limitaciones y resultados por consulta. SHALL identificar las métricas como basadas en juicios automáticos y distinguir resultados medidos de estimaciones o datos publicados por terceros.

#### Scenario: Ejecución completa
- **WHEN** se completa una ejecución con los modelos disponibles y una matriz AI-only completa
- **THEN** el informe muestra las métricas por modelo y los datos necesarios para reproducirla, sin presentar los juicios automáticos como gold humano

#### Scenario: Ejecución parcial
- **WHEN** al menos un modelo falla o faltan juicios necesarios
- **THEN** el informe señala la cobertura y las limitaciones sin declarar una comparación completa

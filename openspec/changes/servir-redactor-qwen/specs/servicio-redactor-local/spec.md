# Spec Delta

## Purpose

Ofrecer inferencia local del modelo redactor seleccionado para futuros clientes
de egIA, de forma independiente del servicio de embeddings.

## ADDED Requirements

### Requirement: Servicio redactor disponible en Compose
La configuración de Compose SHALL arrancar automáticamente un servicio de inferencia independiente para Qwen2.5 1.5B Instruct Q6_K GGUF y SHALL exponer su estado de salud.

#### Scenario: Arranque normal
- **WHEN** se inicia la pila con los recursos y artefactos necesarios
- **THEN** el servicio redactor arranca y comunica cuándo está preparado para recibir peticiones

#### Scenario: Fallo de preparación o carga
- **WHEN** el modelo no puede descargarse o cargarse
- **THEN** el servicio informa el fallo y no se presenta como preparado

### Requirement: Artefactos reproducibles y persistentes
El servicio SHALL obtener el modelo y el tokenizador de revisiones identificadas y reutilizar sus artefactos desde almacenamiento persistente.

#### Scenario: Primer arranque sin caché
- **WHEN** no existen los artefactos requeridos y el origen está disponible
- **THEN** se descargan los artefactos fijados y se usan para cargar el modelo

#### Scenario: Reinicio con caché completa
- **WHEN** los artefactos fijados ya están disponibles en la caché
- **THEN** se reutilizan sin exigir una nueva descarga

#### Scenario: Artefacto incorrecto o incompleto
- **WHEN** no es posible verificar o cargar el artefacto fijado
- **THEN** el servicio informa el error sin sustituirlo silenciosamente por otro modelo o revisión

### Requirement: Inferencia local accesible
El servicio SHALL ofrecer un endpoint compatible con chat completions de OpenAI a los clientes de la red de Compose y permitir comprobar una generación real.

#### Scenario: Petición de generación
- **WHEN** un cliente autorizado envía mensajes válidos al servicio preparado
- **THEN** recibe una respuesta generada por el modelo seleccionado

#### Scenario: Acceso desde el host
- **WHEN** se habilita el puerto para comprobación local
- **THEN** el enlace por defecto solo acepta conexiones del host local

### Requirement: Coexistencia con embeddings
El despliegue SHALL conservar el endpoint de embeddings existente y permitir verificar ambos servicios compartiendo la GPU.

#### Scenario: Pila iniciada en frío
- **WHEN** se arranca la pila desde servicios detenidos con los recursos requeridos
- **THEN** ambos servicios alcanzan estado preparado y responden a una petición de su tipo

#### Scenario: Recursos insuficientes
- **WHEN** no hay memoria GPU suficiente para cargar el redactor
- **THEN** el fallo del redactor es explícito y no se presenta como una generación correcta

### Requirement: Operación documentada
La documentación SHALL describir el arranque, la comprobación de salud y generación, la caché, los requisitos de GPU y las limitaciones conocidas del modelo.

#### Scenario: Comprobación operativa
- **WHEN** una persona sigue las instrucciones documentadas con las dependencias disponibles
- **THEN** puede comprobar la salud y obtener una respuesta de prueba sin interpretar dicha respuesta como validación de calidad

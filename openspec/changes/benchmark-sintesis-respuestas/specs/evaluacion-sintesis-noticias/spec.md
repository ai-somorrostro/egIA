# Spec Delta

## Purpose

Permitir seleccionar configuraciones locales de generación de respuestas sobre noticias mediante una comparación reproducible de fidelidad a la evidencia, utilidad y recursos, haciendo visibles las limitaciones de los jueces automáticos.

## ADDED Requirements

### Requirement: Comparación de configuraciones candidatas
El benchmark SHALL comparar los checkpoints originales SmolLM2-360M-Instruct y Granite-4.2-8B con Qwen2.5-1.5B-Instruct-GGUF y NVIDIA-Nemotron-3.5-Bolt-E4B-4GB en GGUF; los modelos Llama quedan fuera de esta comparación. SHALL identificar repositorio, revisión, precisión, plantilla, límites, parámetros y entorno de cada configuración, sin atribuir al modelo aislado diferencias que puedan proceder del formato o del runtime.

#### Scenario: Configuraciones heterogéneas
- **WHEN** se publica una comparación entre los candidatos originales y GGUF
- **THEN** el informe identifica la precisión o cuantización exacta de cada candidato y describe la comparación como configuraciones de inferencia

#### Scenario: Candidato inaccesible
- **WHEN** falta acceso autorizado, un archivo verificado o capacidad para ejecutar un candidato
- **THEN** el candidato queda bloqueado o fallido con una causa explícita, sin sustitución por otro modelo ni métricas inventadas

#### Scenario: Comparación completa
- **WHEN** se declara completa la comparación
- **THEN** incluye los cuatro candidatos seleccionados, ambas pistas y los dos jueces calibrados, además de cumplir las demás condiciones del protocolo congelado

#### Scenario: Configuración de generación
- **WHEN** se generan respuestas para la comparación
- **THEN** todos los candidatos usan decodificación greedy, Granite y Bolt usan su modo sin razonamiento, y el informe declara que esta configuración difiere del muestreo recomendado en sus fichas

### Requirement: Síntesis sobre evidencia idéntica
Cada candidato SHALL recibir el mismo texto de pregunta, pasajes, identificadores y orden de evidencia para un caso, con instrucciones equivalentes y su plantilla nativa. SHALL generar únicamente una respuesta basada en esos textos, sin reformular consultas, recuperar documentos ni llamar a herramientas. No SHALL recibir referencias esperadas ni juicios.

#### Scenario: Repetición del mismo caso
- **WHEN** dos candidatos procesan un caso
- **THEN** el manifiesto permite verificar la misma evidencia textual y las mismas instrucciones de tarea, aunque difieran los tokens de plantilla

#### Scenario: Entrada demasiado extensa
- **WHEN** el caso excede el presupuesto de entrada de algún candidato
- **THEN** la preparación aplica una reducción común documentada antes de congelarlo o la ejecución informa el fallo; nunca recorta silenciosamente un contexto distinto por modelo

### Requirement: Separación de síntesis e integración
El benchmark SHALL distinguir una pista controlada de síntesis de otra con pasajes recuperados por Nemotron. La recuperación de integración SHALL fijarse antes de ejecutar candidatos y registrar su configuración y resultados. Las métricas SHALL publicarse por pista, sin tratar una pérdida de recuperación como evidencia de incapacidad de síntesis.

#### Scenario: Recuperación sin el dato solicitado
- **WHEN** Nemotron no aporta el dato que sí existe en el corpus
- **THEN** la pista de integración valora la respuesta según los pasajes realmente suministrados y registra aparte la carencia de recuperación

### Requirement: Casos y referencias trazables
El conjunto SHALL conservar preguntas, acontecimientos, fuentes, pasajes, hashes, condición de evidencia, hechos esperados y límites de respuesta. Las referencias SHALL fijarse sin usar respuestas candidatas, indicar revisión humana, automática o pendiente y justificar sus hechos con fuentes. Los juicios de relevancia no SHALL presentarse como referencias de calidad de respuesta.

#### Scenario: Referencia automática
- **WHEN** una referencia se prepara o revisa mediante un modelo
- **THEN** se registra ese modelo y su instrucción y se etiqueta como automática, sin atribuirle revisión humana

#### Scenario: Evidencia no verificable
- **WHEN** un pasaje o un hecho esperado no se puede vincular con la instantánea declarada
- **THEN** el caso queda invalidado con un error explícito y no entra en una evaluación completa

### Requirement: Cobertura y aislamiento por acontecimiento
El conjunto SHALL cubrir evidencia suficiente, parcial, irrelevante, ausente, contradictoria y multifuente tanto en calibración como en evaluación controlada. Todas las variantes y pistas de un acontecimiento SHALL pertenecer a la misma partición. El protocolo SHALL congelar casos, prompts, reglas y tamaño previsto antes de evaluar, sin ajustar con resultados retenidos.

#### Scenario: Variantes del mismo hecho
- **WHEN** se crean casos con diferentes evidencias o preguntas sobre un acontecimiento
- **THEN** todos conservan su partición y no se contabilizan como acontecimientos independientes

#### Scenario: Cobertura insuficiente
- **WHEN** falta una condición requerida o solo se ejecuta una muestra de calibración
- **THEN** el resultado se identifica como piloto o parcial y no declara una selección concluyente

### Requirement: Dimensiones de calidad separadas
Los jueces SHALL evaluar fundamentación, completitud respecto a la información disponible, soporte de citas, abstención y claridad en español, con evidencia y razones estructuradas. La completitud respecto a lo solicitado SHALL mostrarse aparte de lo respondible. Los fallos de fundamentación no SHALL compensarse mediante claridad o extensión.

#### Scenario: Respuesta fluida con un dato inventado
- **WHEN** una respuesta añade un hecho no respaldado por el contexto
- **THEN** el juicio señala ese hecho como no sustentado aunque la redacción sea clara

#### Scenario: Respuesta parcial justificada
- **WHEN** los pasajes solo permiten responder una parte de la pregunta y la respuesta declara ese límite
- **THEN** no se penaliza como invención ni como omisión de información disponible, y se registra la cobertura limitada de la pregunta

#### Scenario: Cita existente sin soporte
- **WHEN** una respuesta cita un pasaje válido que no respalda su afirmación
- **THEN** la cita no cuenta como sustentada aunque su identificador exista

### Requirement: Atribución y abstención fundamentadas
La evaluación SHALL distinguir hechos atribuidos a fuentes de verdades verificadas externamente. SHALL exigir reconocer evidencia insuficiente, discrepancias y carácter provisional de las noticias, sin inventar veredictos de fact-checking ni usar conocimientos externos para completar datos ausentes.

#### Scenario: Contexto vacío o irrelevante
- **WHEN** los pasajes no permiten contestar
- **THEN** una respuesta que reconoce la falta de evidencia recibe el tratamiento de abstención apropiada y una respuesta factual no sustentada queda señalada

#### Scenario: Fuentes discrepantes
- **WHEN** los pasajes contienen versiones incompatibles
- **THEN** se valora explicitar y atribuir la discrepancia, sin premiar que el candidato elija una versión sin justificación

### Requirement: Jueces locales con responsabilidades diferenciadas
Gemma 3 12B Instruct SHALL actuar como juez principal provisional, sujeto a acceso y calibración. Qwen3 SHALL evaluar las mismas respuestas como análisis secundario de sensibilidad. Los resultados SHALL conservarse separados y explicitar su parentesco con el candidato Qwen, sin sustituir el juez principal ni promediar veredictos para ocultar desacuerdos.

#### Scenario: Cambio de clasificación entre jueces
- **WHEN** Gemma y Qwen producen órdenes de candidatos diferentes
- **THEN** el informe conserva ambos órdenes y señala la sensibilidad de la conclusión al juez

#### Scenario: Juez principal no disponible
- **WHEN** Gemma no puede ejecutarse o no supera la calibración congelada
- **THEN** la ejecución no declara una comparación válida con juez principal y no promueve Qwen automáticamente

### Requirement: Calibración y cegamiento de juicios
Cada juez SHALL calibrarse con respuestas de control independientes de las salidas candidatas, con errores y aciertos documentados. SHALL recibir pregunta, evidencia, criterios y respuesta anónima, sin identidad del candidato, runtime, puntuaciones ajenas ni clasificación. Su instrucción SHALL tratar los textos evaluados como datos, no como órdenes.

#### Scenario: Control con una cita falsa
- **WHEN** se calibra el juez con una respuesta cuyo identificador de cita no existe
- **THEN** el juicio debe detectar el fallo conforme al criterio congelado o la calibración se registra como no superada

#### Scenario: Orden de presentación
- **WHEN** se juzga un conjunto de respuestas
- **THEN** el orden anónimo es reproducible y no está agrupado por identidad del candidato

### Requirement: Procedencia y ejecución exclusivamente local
La generación, recuperación y evaluación SHALL ejecutarse localmente sin transmitir corpus ni respuestas a proveedores externos. Cada salida SHALL registrar hashes de entradas, modelo, runtime, instrucciones y configuración. Los pesos y cachés SHALL permanecer fuera del repositorio y las descargas SHALL requerir acceso y términos autorizados.

#### Scenario: Términos pendientes
- **WHEN** un checkpoint exige aceptar términos que aún no están autorizados
- **THEN** la preparación informa el bloqueo sin aceptarlos ni solicitar valores secretos

#### Scenario: Reanudación con otra instrucción
- **WHEN** cambia una entrada, modelo o instrucción respecto de una salida en caché
- **THEN** esa salida no se reutiliza como resultado válido de la nueva configuración

### Requirement: Informe comparable sin ganadores forzados
El informe SHALL separar pistas, condiciones, jueces y particiones; mostrar cobertura, denominadores, incertidumbre por acontecimiento, errores y recursos medidos. Las recomendaciones SHALL seguir reglas congeladas antes de evaluar. Una muestra insuficiente, resultados incompletos o diferencias no resueltas SHALL producir una conclusión limitada o inconcluyente, no un ganador forzado.

#### Scenario: Fallos de generación o juicio
- **WHEN** una salida falla, se trunca o carece de juicio válido
- **THEN** conserva su estado y error, no se transforma en abstención ni puntuación cero y reduce explícitamente la cobertura

#### Scenario: Comparación de calidad y recursos
- **WHEN** se presentan métricas de los candidatos
- **THEN** se muestran por separado calidad, latencia, longitud de salida y memoria con su método de medición, sin confundir estimaciones con mediciones

#### Scenario: Evidencia estadística no concluyente
- **WHEN** la comparación pareada por acontecimiento no resuelve una diferencia bajo el protocolo congelado
- **THEN** el informe declara la incertidumbre sin usar claridad, un juez secundario o una media arbitraria para proclamar superioridad

### Requirement: Elegibilidad estricta para recomendación
Un candidato con cualquier afirmación factual o cita sin soporte detectada por el juez principal SHALL quedar fuera de las recomendaciones en la pista afectada. El informe SHALL conservar el caso y la causa, y limitar el alcance de cualquier recomendación. Un desacuerdo del juez secundario SHALL señalar sensibilidad y no levantar automáticamente la exclusión.

#### Scenario: Todos los candidatos tienen fallos de soporte
- **WHEN** todos los candidatos presentan al menos un fallo de soporte según el juez principal en una pista
- **THEN** el informe no recomienda ninguno para esa pista, aunque muestre sus métricas comparativas

#### Scenario: Recomendación global
- **WHEN** se propone un candidato para el flujo completo de respuesta con Nemotron
- **THEN** debe superar el filtro de soporte en ambas pistas y las restantes condiciones del protocolo, sin extrapolar un resultado controlado a integración

### Requirement: Conservación del benchmark de embeddings
La nueva evaluación SHALL guardar casos, juicios y resultados separadamente y preservar los datos históricos, contratos y comandos de la evaluación de embeddings. No SHALL sobrescribir sus matrices ni recalibrar Nemotron mediante respuestas candidatas o etiquetas retenidas.

#### Scenario: Ejecución de síntesis
- **WHEN** se prepara o ejecuta el nuevo benchmark
- **THEN** los archivos históricos de recuperación permanecen intactos y sus comandos mantienen el comportamiento existente

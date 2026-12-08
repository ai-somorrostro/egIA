# Tasks

## Status

El piloto externo de SmolLM2 y Qwen2.5 terminó, pero no satisface la ejecución
integrada aquí prevista. Véanse la procedencia, los resultados y los límites en
el [README de síntesis](../../../evaluation/synthesis/README.md). Sus juicios
son provisionales, no calibrados; no se marca como completada la comparación
OpenSpec. Las tareas de rutas experimentales retiradas se reabren para no
presentarlas como implementación disponible. No se borran datos ni auditorías.

## 1. Contratos y datos de síntesis

- [x] 1.1 Definir bajo `evaluation/synthesis/` los contratos de caso, referencia, protocolo y estados de ejecución descritos en el diseño; verificar con pruebas pequeñas en `tests/evaluation/test_synthesis_dataset.py` el rechazo de identificadores duplicados, referencias ausentes y mezcla de acontecimientos entre particiones.
- [x] 1.2 Implementar la carga de pasajes desde la instantánea local, reutilizando limpieza y metadatos existentes sin modificar fuentes; verificar hashes, procedencia de pasajes y error explícito por corpus ausente o alterado con fixtures temporales.
- [x] 1.3 Preparar en `evaluation/dataset/synthesis/` los casos controlados y sus referencias, ampliando acontecimientos verificables y cubriendo todas las condiciones en ambas particiones; entregar un resumen de cobertura y revisión que distinga referencias automáticas, humanas y pendientes, y probar que una cobertura incompleta solo permite piloto.
- [x] 1.4 Documentar el contrato, las transformaciones controladas de evidencia, la disponibilidad local del corpus y el aislamiento de referencias en el README del nuevo módulo; comprobar que el validador documentado acepta los casos revisados y rechaza una referencia cuyo soporte no existe.

## 2. Preparación verificable de modelos y entornos

- [x] 2.1 Resolver los perfiles del diseño a revisiones inmutables, archivos reales, hashes, licencias, plantillas, límites y versiones de runtime; entregar el manifiesto sin valores inventados y documentar bloqueos de acceso, incluida la procedencia del GGUF de Gemma.
- [x] 2.2 Añadir preparación y comprobación previa de artefactos en cachés externas, con términos y acceso autorizados antes de descargar; probar que un hash incorrecto o un permiso pendiente produce bloqueo explícito sin aceptar términos, leer archivos secretos ni sustituir modelos.
- [x] 2.3 Preparar entornos aislados solo con dependencias necesarias y verificar inferencia mínima local de cada perfil autorizado, conservando configuración, finalización y recursos observados; documentar como bloqueado cualquier perfil no verificable y no afirmar compatibilidad por la ficha del modelo.
- [x] 2.4 Documentar versiones, comandos comprobados, permisos requeridos y planificación secuencial de GPU; verificar que la comprobación previa no detiene procesos ajenos y que pesos y entornos quedan fuera del árbol versionado.
- [x] 2.5 Actualizar inicialmente la selección de candidatos, el manifiesto y la documentación para comparar SmolLM2 y Qwen2.5; conservar la procedencia histórica sin presentar Llama como requisito o bloqueo de esta comparación.
- [x] 2.6 Incorporar Granite-4.2-8B original y Nemotron-3.5-Bolt-E4B-4GB GGUF a los perfiles, el manifiesto y la documentación; verificar revisiones, archivos, hashes, licencias, plantillas, límites, runtimes y acceso autorizado sin sustituir modelos.
- [x] 2.7 Verificar inferencia mínima local de Granite y Bolt con decodificación greedy y razonamiento desactivado; conservar configuración y recursos observados, o registrar bloqueo explícito sin detener procesos ajenos.

## 3. Congelación de evidencia y recuperación Nemotron

- [x] 3.1 Implementar empaquetado común de contexto con reserva de salida y conteo por los tokenizadores de SmolLM2 y Qwen2.5, sin recortes específicos por candidato; probar límites, orden estable, registro de omisiones y revisión de hechos respondibles después de una reducción.
- [ ] 3.2 Implementar preparación de integración usando únicamente Nemotron y las funciones de recuperación existentes: agregación por artículo, umbral de calibración, ordenación y fragmento de mayor similitud; probar desempates, resultado vacío y que las etiquetas retenidas y respuestas candidatas no intervienen. La ruta experimental anterior y sus pruebas se retiraron porque no se utilizaron en la ejecución final.
- [x] 3.5 Ampliar el empaquetado común para exigir conteos con los cuatro tokenizadores y verificar que ninguno recibe evidencia recortada de forma distinta.
- [ ] 3.3 Validar compatibilidad de una recuperación conservada antes de reutilizarla y producir una nueva solo si hace falta; verificar que el manifiesto incluye fragmentos, textos, hashes y configuración, y que un resultado histórico incompatible no se acepta silenciosamente.
- [ ] 3.4 Preparar referencias específicas del contexto recuperado y congelar manifiestos por pista; comprobar que una respuesta disponible en el corpus pero ausente del contexto no se etiqueta como respondible y documentar los comandos de preparación probados.

## 4. Generación local reproducible

- [ ] 4.1 Implementar adaptadores para SmolLM2 original en Transformers y Qwen GGUF en llama.cpp, con plantilla nativa y decodificación fijada; probar con dobles de runtime que ambos reciben el mismo payload de tarea y nunca referencias, juicios ni herramientas. Los adaptadores experimentales se retiraron; el piloto usó Docker/vLLM externo.
- [ ] 4.5 Incorporar Granite y Bolt a la generación con sus plantillas nativas, decodificación greedy y razonamiento desactivado; probar aislamiento de referencias y el payload común con los cuatro candidatos. Se conservan perfiles e inferencias mínimas, no los adaptadores retirados ni una evaluación completa con estos candidatos.
- [ ] 4.2 Implementar ejecución secuencial, salud de servicios en loopback y cierre de procesos propios, reutilizando de forma acotada el ciclo de vida existente con valores por defecto compatibles; verificar mediante pruebas de ciclo de vida el cierre tras fallo y la ausencia de cambios en el juez de relevancia.
- [ ] 4.3 Conservar texto bruto, tokens, motivo de finalización, tiempos y memoria, con estados distintos para error, bloqueo, truncación y abstención válida; probar que un límite de generación no se presenta como respuesta completa ni se reintenta por mala calidad.
- [ ] 4.4 Añadir persistencia atómica y reanudación por hashes de entradas, modelo, plantilla y configuración; probar interrupción recuperable e invalidación de caché al cambiar un pasaje o prompt, y documentar generación y reanudación con una ejecución piloto de calibración.

## 5. Jueces, calibración y sensibilidad

- [x] 5.1 Crear la rúbrica y el esquema de respuesta de síntesis separados del esquema de relevancia, con soporte de afirmaciones, completitud respondible, citas, abstención, atribución y claridad; probar cita inexistente, cita válida sin soporte, campos no aplicables y evidencia no localizable.
- [ ] 5.2 Preparar controles independientes de respuestas candidatas con aciertos, errores críticos y versiones equivalentes breves y extensas; entregar etiquetas y procedencia revisadas, y probar que un control crítico fallido impide declarar calibrado a ese juez.
- [ ] 5.3 Implementar Gemma como principal y Qwen3 como secundario sobre las mismas respuestas anónimas y en orden reproducible; probar aislamiento entre juicios, ausencia de identidad de candidato en el payload y bloqueo sin promoción de Qwen cuando Gemma falla.
- [x] 5.4 Añadir validación y un único reintento correctivo de formato para juicios, conservando intentos y claves de caché por juez, referencia y calibración; probar juicio inválido persistente, cambios de rúbrica y reanudación sin regenerar respuestas candidatas.
- [ ] 5.5 Documentar y ejecutar calibración local de ambos jueces exclusivamente con controles y casos de calibración; entregar diagnósticos y parámetros congelados, o un bloqueo explícito, sin presentar juicios automáticos como gold humano.

## 6. Métricas e informe de selección

- [ ] 6.1 Implementar métricas separadas por pista, condición y juez, con denominadores explícitos, no aplicables y tasa de finalización; probar que fallos y truncaciones reducen cobertura sin transformarse en puntuaciones cero ni abstenciones.
- [ ] 6.2 Agregar variantes por acontecimiento y calcular diferencias sobre casos válidos comunes con intervalos por remuestreo de acontecimientos; probar con datos sintéticos pequeños que las variantes no inflan el número de acontecimientos y que se muestran exclusiones, semilla y configuración.
- [ ] 6.3 Implementar el filtro estricto confirmado y conclusiones por pista: cualquier afirmación factual o cita sin soporte detectada por Gemma excluye la recomendación correspondiente; probar todos los candidatos excluidos, elegibilidad distinta entre pistas, desacuerdo de Qwen e incertidumbre sin ganador forzado.
- [ ] 6.4 Generar informe y resultados estructurados con procedencia, cobertura, dimensiones, sensibilidad, errores y recursos medidos por fase; verificar un informe de fixture parcial y otro completo sin mezclar jueces, pistas, precisiones ni métricas de calibración y evaluación.
- [ ] 6.5 Documentar interpretación, limitaciones, política estricta y requisitos de una recomendación global en el README del módulo, enlazándolo desde la documentación de evaluación pertinente; contrastar los ejemplos con los informes realmente producidos.

## 7. Validación integrada y ejecución del benchmark

- [ ] 7.1 Ejecutar las pruebas nuevas y la regresión de evaluación con `python3 -m unittest discover -s tests/evaluation -v`; verificar que el benchmark de embeddings, sus datos históricos y el comportamiento por defecto del juez siguen intactos.
- [ ] 7.2 Ejecutar un piloto local limitado a calibración que cubra generación y ambos jueces; verificar hashes idénticos de evidencia entre candidatos, cierre de procesos, reanudación y mediciones reales, sin abrir ni puntuar casos retenidos.
- [ ] 7.3 Congelar antes de evaluación el protocolo, tamaño y composición de la muestra, referencias, prompts, presupuestos, controles de jueces y parámetros de incertidumbre; entregar hashes y validación de cobertura sin cambiar la política estricta ya confirmada.
- [ ] 7.4 Ejecutar las dos pistas con SmolLM2, Qwen2.5, Granite y Bolt y los jueces autorizados y producir un informe nuevo; comprobar cobertura completa o estado parcial explícito, conclusiones de sensibilidad y ausencia de un ganador inventado, manteniendo el despliegue en producción fuera de alcance.

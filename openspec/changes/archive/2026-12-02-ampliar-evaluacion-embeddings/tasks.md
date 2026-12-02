# Tasks

## 1. Ampliación del conjunto de consultas

- [x] 1.1 Inventariar la instantánea elegible por acontecimientos, fuentes y artículos; verificar mediante el manifiesto y los artículos fuente que hay suficientes hechos distintos para proponer al menos 15 consultas.
- [x] 1.2 Añadir al menos 15 consultas en español con respuesta esperada o rúbrica de relevancia, asignando al menos cinco a calibración y diez a evaluación; verificar los mínimos y que ningún acontecimiento aparece en ambas particiones.
- [x] 1.3 Añadir pruebas para el mínimo de consultas, las particiones por acontecimiento y las rúbricas; actualizar la documentación del conjunto para explicar cómo se seleccionaron las consultas y cómo se evita contar paráfrasis de un mismo hecho como evidencia independiente.

## 2. Juez local y matriz AI-only

- [x] 2.1 Seleccionar y fijar un checkpoint y runtime local compatibles con artículos completos y salida estructurada; verificar una inferencia de humo con evidencia textual válida y confirmar que no requiere transmitir texto a servicios externos.
- [x] 2.2 Implementar el juicio local ciego a los resultados de embeddings, con relevancia, enfoques, extractos verificables, razonamiento, procedencia y caché reanudable; añadir pruebas para salidas inválidas, evidencia ausente, errores y reanudación sin duplicar decisiones.
- [x] 2.3 Crear una matriz AI-only independiente para todas las parejas consulta-artículo elegibles, conservando intacto `judgments.json`; verificar cobertura completa, trazabilidad de cada evidencia y que el hash del conjunto histórico no cambió.
- [x] 2.4 Documentar el modelo juez fijado, sus parámetros, la generación/reanudación de la matriz y sus limitaciones; verificar los comandos documentados con una ejecución local pequeña.

## 3. Integración y evaluación

- [x] 3.1 Actualizar el benchmark para cargar únicamente la matriz AI-only, calibrar con la partición de calibración y medir solo la partición de evaluación; añadir pruebas que detecten fuga de etiquetas entre particiones y exclusión de juicios humanos.
- [x] 3.2 Actualizar el informe y la documentación para incluir consultas y acontecimientos por partición, versión/procedencia del juez, cobertura y estado parcial, identificando los resultados como automáticos y no como gold humano; comprobar que los informes reflejan los datos guardados.
- [x] 3.3 Ejecutar las pruebas de anotaciones y benchmark y una comparación de los cuatro embeddings sobre la nueva matriz; verificar que cada fallo o cobertura incompleta se informa explícitamente y que las ejecuciones anteriores permanecen intactas.

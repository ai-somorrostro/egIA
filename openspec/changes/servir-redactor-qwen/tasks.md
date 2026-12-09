# Tasks

## 1. Runtime y artefactos

- [ ] 1.1 Seleccionar una imagen vLLM distribuible y fijar una versión compatible con el plugin GGUF; construirla con el plugin instalado y verificar que ambos están disponibles sin instalar paquetes en el arranque.
- [x] 1.2 Preparar la descarga de los artefactos y revisiones fijados en el diseño a una caché persistente; probar de forma aislada y sin relanzar la pila los casos de caché vacía, reutilización sin red de descarga, fallo de descarga y rechazo de un GGUF con hash incorrecto sin cambiar de modelo.
- [ ] 1.3 Documentar la procedencia de la imagen, el modelo, el tokenizador, sus revisiones y la caché; comprobar que no se necesitan rutas de sesión ni pesos dentro del repositorio.

## 2. Servicio Compose

- [x] 2.1 Añadir el servicio de generación independiente con arranque automático, acceso GPU, salud, puerto separado y orden de arranque respecto a embeddings; validar la configuración Compose y comprobar que el endpoint existente conserva su configuración.
- [x] 2.2 Comprobar en la configuración que el endpoint de chat usa un puerto separado y el puerto de host queda en loopback por defecto; dejar la petición real pendiente de la verificación de la persona encargada del otro perfil.
- [ ] 2.3 Documentar arranque, URLs, verificación de salud y generación, variables, requisitos y fallos; revisar las instrucciones sin ejecutarlas contra la pila activa y señalar que la prueba no certifica calidad.

## 3. Despliegue y verificación por la persona encargada del otro perfil

- [ ] 3.1 La persona encargada detiene y relanza la pila cuando corresponda; verifica descarga, salud y una petición real tanto de embeddings como del redactor, y registra configuración y resultados observados.
- [ ] 3.2 La persona encargada verifica la reutilización de caché sin acceso a los orígenes de descarga en un entorno seguro, o registra explícitamente el bloqueo; no borrar volúmenes ni interrumpir servicios ajenos para hacer la prueba.
- [ ] 3.3 La persona encargada comprueba el comportamiento ante recursos GPU insuficientes si es seguro, o documenta explícitamente que no se ha verificado; registra cualquier fallo sin presentarlo como respuesta satisfactoria.

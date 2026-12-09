# Design

## Context

Compose ya sirve Nemotron mediante `vllm` para embeddings con un presupuesto
GPU de 0.5. El piloto de síntesis usó Qwen GGUF con vLLM 0.34.0, el plugin
`vllm-gguf-plugin` 0.0.5, contexto 8192 y utilización GPU 0.4. La coexistencia
se probó con una petición cada vez, no con carga concurrente; véase
[el informe](../../../docs/benchmarks/llm-expanded-20261207.md).
La pila activa se ejecuta en otro perfil: la persona encargada de ese perfil
será quien la detenga y vuelva a levantar con la configuración preparada.

## Goals / Non-Goals

**Goals:**

- Reproducir la configuración probada cuando sea viable y preparar la
  comprobación del arranque de ambos servicios desde un estado frío.
- Conservar los artefactos fuera del repositorio y dar errores explícitos.

**Non-Goals:**

- Implementar FastAPI, el agente, recuperación o una política de prompts.
- Certificar fidelidad, citas, seguridad de las respuestas o capacidad de carga.

## Decisions

### Servidor independiente y compatible

Añadir un segundo servicio vLLM de generación en la red `backend`, con nombre
de modelo estable, puerto interno separado y comprobación de salud. Mantener
intacto el servicio de embeddings y su dirección. Publicar, si se configura,
un puerto distinto en loopback por defecto para las pruebas desde el host.
Un servicio separado evita mezclar el runner de embeddings con generación y
permite reiniciar o diagnosticar cada uno sin cambiar el contrato del otro.
La alternativa de sustituir el servidor actual rompería embeddings.

### Misma configuración de modelo

Usar `Qwen/Qwen2.5-1.5B-Instruct-GGUF` en la revisión
`91cad51170dc346986eccefdc2dd33a9da36ead9`, archivo
`qwen2.5-1.5b-instruct-q6_k.gguf`, y el tokenizador/config de
`Qwen/Qwen2.5-1.5B-Instruct` en la revisión
`989aa7980e4cf806f80c7fef2b1adb7bc71aa306`. El benchmark cargó el GGUF
con tokenizador y configuración separados; el checkpoint sin cuantizar no
sería la misma configuración evaluada.

Fijar versiones de imagen y plugin compatibles, instalar el plugin al construir
la imagen en lugar de depender de una instalación en cada arranque, y comprobar
su disponibilidad. El identificador de imagen local del piloto no garantiza
que otro despliegue pueda obtenerla; verificar una referencia distribuible.
Usar inicialmente contexto 8192, `bfloat16` y utilización GPU 0.4, sujetos a
la verificación real con la pila. Los parámetros de generación del piloto no
constituyen una política obligatoria para clientes futuros.

### Descarga inicial y caché

Preparar automáticamente los archivos fijados en una caché persistente al
arrancar; identificar y comprobar el GGUF con el SHA-256 registrado en
`evaluation/synthesis/models.json`. Descargar únicamente los archivos de
tokenizador y configuración necesarios de la revisión fijada. Una caché
completa debe permitir reiniciar sin acceso a la red; un error o archivo
inválido debe ser visible y nunca sustituirse silenciosamente. No depender
de rutas particulares de la sesión del benchmark.

### Recursos compartidos

Planificar el arranque para que embeddings esté sano antes de cargar Qwen,
evitando competir por memoria durante la inicialización de ambos. Esto
introduce una dependencia de arranque, no una dependencia de peticiones.
La persona encargada del otro perfil verificará arranque en frío, reinicio y
una petición por servicio. No detener ni relanzar la pila activa durante la
preparación. No afirmar capacidad concurrente sin medirla. Si no caben,
informar el bloqueo y revisar la configuración en lugar de cambiar de modelo.

## Risks / Trade-offs

- [Descarga o dependencia indisponible] → mostrar el fallo y conservar la
  caché; probar también el reinicio sin red.
- [Contención o cambios en disponibilidad de GPU] → comprobar ambos
  endpoints, salud y logs con el hardware real; los valores del piloto no
  garantizan despliegue bajo carga.
- [Errores de atribución y citas] → documentar las limitaciones observadas;
  la respuesta de prueba solo verifica conectividad e inferencia.
- [Acceso al endpoint] → mantener el acceso de host en loopback por defecto;
  la interfaz futura de usuarios y su autenticación quedan fuera de alcance.

## Migration Plan

Preparar la configuración, imagen, pruebas no disruptivas e instrucciones de
despliegue sin detener ni relanzar la pila activa. La persona encargada del
otro perfil decidirá cuándo detenerla y levantar la configuración nueva.
Esa persona verificará descarga, salud y generación de ambos servicios y, si
dispone de un entorno seguro, la reutilización de caché sin red de descarga.
Hasta recibir esos resultados, el despliegue y la coexistencia quedarán
pendientes de verificación. Documentar la configuración anterior de Compose
como vía de retirada; no borrar cachés ni datos automáticamente.

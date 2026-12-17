# Informe sobre las fuentes de información de egIA

**Fecha de consulta: 17 de diciembre de 2026.** Según la información facilitada por el equipo, egIA es un **proyecto educativo sin finalidad comercial**. Análisis orientativo para España y la Unión Europea; no sustituye un dictamen jurídico. Las condiciones pueden cambiar y su aplicación depende del contenido concreto, del titular, del acceso, del uso y de los acuerdos existentes. No se han revisado contratos o permisos privados de egIA.

## Resumen ejecutivo

**El carácter educativo y no comercial facilita algunos usos, pero no acredita un permiso general para alimentar el RAG y entrenar modelos con todas las fuentes.** La licencia no comercial de elDiario.es y las condiciones del RSS de RTVE son especialmente relevantes para egIA, cada una dentro de su ámbito. También pueden ser aplicables límites legales de cita o docencia si se cumplen todos sus requisitos. Cuando no exista una base suficiente, la alternativa más segura es obtener licencias que cubran expresamente la extracción, conservación, indexación, uso en RAG y publicación de resultados.

- **20minutos, El País y El Mundo** publican reservas expresas referidas a minería de textos y datos; 20minutos y El Mundo mencionan además el entrenamiento o ajuste de IA. Atresmedia declara una reserva para los sitios del grupo. En estos casos, salvo que un jurista confirme una excepción aplicable, solicitar licencia antes de continuar con esos usos.
- **elDiario.es** ofrece una licencia **CC BY-NC 4.0** para sus contenidos propios. El carácter no comercial declarado de egIA hace de ella una opción especialmente viable para sus usos cubiertos, con atribución y demás condiciones; no autoriza automáticamente contenido de terceros ni usos comerciales posteriores. **OKDIARIO** menciona CC BY-NC 3.0 España, pero su aviso contiene cláusulas difíciles de conciliar: pedir aclaración escrita antes de depender de ella.
- **RTVE** describe una licencia limitada para su RSS: título, sumario y enlace, bajo condiciones, sin explotación económica ni noticias completas. El uso no comercial declarado permite estudiar esta alternativa; no es un permiso general para scrapear artículos o alimentar el RAG con textos completos.
- El código contempla mostrar el **cuerpo completo** mediante una API y devolver **fragmentos**; estas salidas requieren un análisis independiente de la ingesta. Citar al medio o usar un modelo local no resuelve por sí solo los derechos.
- `robots.txt` expresa reglas técnicas por agente y ruta, no una licencia de propiedad intelectual. Un bloqueo de un bot de IA es una señal relevante, pero no demuestra por sí solo que el agente de egIA esté bloqueado ni determina automáticamente todos los efectos jurídicos del uso.

## Alcance: qué hace egIA

El inventario se ha contrastado con [las URL configuradas](../data/url.txt), [el registro de medios](../ingest/sources/media_registry.py) y [el scraper](../ingest/scraper/news_scraper.py). Hay 14 claves de medios configuradas; configuración no demuestra que todos se hayan descargado con éxito ni que estén activos en un despliegue concreto. `eitb` corresponde a **orain.eus**, y `lacuatro` a **mediasetinfinity.es**. La Información se captura bajo 20minutos, pero merece revisión separada por su titularidad.

El scraper descubre enlaces y solicita artículos en Markdown mediante Firecrawl. Según el [README](../README.md), el pipeline limpia y conserva el corpus, guarda texto en PostgreSQL, crea fragmentos y embeddings en Elasticsearch y utiliza pasajes en el contexto de un LLM local. [El esquema de respuesta](../api/schemas.py) incluye `chunk_text` y el detalle del artículo incluye `body`; [el servicio de síntesis](../api/services/synthesis.py) también contempla una respuesta extractiva. No se ha comprobado el estado de servidores, corpus o permisos privados en ejecución.

**Punto técnico importante:** el flujo actual localizado utiliza `client.scrape(...)`; en el código examinado no se ha identificado una comprobación propia de `robots.txt` antes de esas llamadas. El método independiente `crawl()` de [FirecrawlClient](../ingest/firecrawl/client.py) tiene `ignore_robots_txt=True` por defecto, pero **eso no demuestra que el flujo actual use `crawl()` ni que `/scrape` ignore robots**. Hay que verificar el comportamiento de la versión desplegada y el `User-Agent` realmente enviado, sin asumirlo por el nombre del producto.

## Cómo leer la matriz

- **R: revisar/licenciar**: no hay permiso suficiente acreditado para el uso descrito o existe oposición; solicitar licencia o dictamen antes de usarlo. No significa que una excepción legal nunca pueda aplicar.
- **C: condicionado**: existe una licencia identificada potencialmente aplicable, solo dentro de su ámbito y condiciones.
- **I: indeterminado**: evidencia insuficiente; no debe interpretarse como permiso.

Las columnas se refieren a: **S**, descarga automatizada y conservación del texto; **RAG**, indexación, embeddings, recuperación y uso de fragmentos por el modelo; **FT**, ajuste fino/entrenamiento; **P**, exposición de texto o fragmentos al público. Se valoran teniendo en cuenta la finalidad educativa y no comercial declarada; no se ha confirmado si el servicio es público o restringido a un centro educativo. No se incluyen aquí meros enlaces ni afirmaciones fácticas propias como autorización para copiar una obra.

| Fuente | S | RAG | FT | P | Base de la valoración |
|---|---|---|---|---|---|
| 20minutos | R | R | R | R | Reserva expresa de minería, scraping y usos de IA; `FirecrawlAgent` restringido en robots. |
| La Información | I | I | I | I | El propio aviso de 20minutos identifica otro titular y condiciones propias. Mismo robots del dominio. |
| Antena 3 | R | R | R | R | Reserva de Atresmedia para sitios del grupo; alcance y señal mecánica deben verificarse. |
| Público | R | R | R | R | Reserva general de derechos; no se ha identificado en lo consultado una licencia de IA. |
| ORAIN / EITB | R | R | R | R | Aviso limita uso a personal y no comercial y exige autorización para productos derivados, salvo lo legalmente permitido. |
| G24 | R | R | R | R | Aviso exige permiso para reproducción y tratamiento informático, con salvedad de usos legalmente permitidos. |
| Telecinco | R | R | R | R | Condiciones de Mediaset reservan reproducción y transformación. |
| Cuatro / Mediaset Infinity | R | R | R | R | Mismas condiciones generales identificadas; comprobar condiciones particulares. |
| RTVE | R | R | R | R/C | RSS limitado bajo condiciones; no cubre automáticamente artículos completos ni RAG. |
| El Correo | R | R | R | R | Bloqueos a bots de IA; aviso localizado corresponde al sitio de suscripciones, no prueba por sí solo las condiciones de la portada. |
| El País | R | R | R | R | Reserva expresa citando el artículo 67.3 y bloqueo de varios agentes. |
| El Mundo | R | R | R | R | Política específica prohíbe scraping y entrenamiento sin permiso, con salvedad de investigación científica cualificada. |
| La Razón | R | R | R | R | Robots bloquea bots de IA; condiciones localizadas de suscripciones no prueban por sí solas las de todo el diario. |
| elDiario.es | C | C | C | C | CC BY-NC 4.0 para contenido propio y uso no comercial; verificar derechos de terceros, atribución y caso de uso. |
| OKDIARIO | I | I | I | I | El aviso menciona CC BY-NC 3.0 ES y simultáneamente autorización previa; resolver contradicciones y terceros. |

En las fuentes marcadas **R**, el paso recomendado es detener la incorporación de nuevos textos y solicitar permisos o una valoración jurídica específica. La conservación y el uso de copias ya existentes requieren una decisión documentada: no se presupone que cualquier copia anterior sea automáticamente ilícita ni que se pueda conservar indefinidamente.

## Evidencia y condiciones por fuente

### 20minutos

- El [aviso legal vigente enlazado desde su portada](https://www.20minutos.es/documento/legal/) reserva expresamente, con referencia al artículo 67.3, minería, scraping, crawling y tratamiento automatizado, incluyendo entrenamiento, ajuste fino, evaluación y mejora de IA, tanto para fines comerciales como no comerciales. El uso general fuera de las salvedades legales exige autorización.
- Su [robots.txt](https://www.20minutos.es/robots.txt) agrupa `FirecrawlAgent` entre agentes de IA y establece `Disallow: /`, con excepciones para rutas comerciales concretas. Esto no identifica por sí mismo el agente efectivo de la instalación de egIA.
- **Decisión:** solicitar licencia escrita para ingesta, RAG, exposición y FT. Una reserva técnica dirigida a ciertos agentes debe interpretarse según su alcance y finalidad, no como una prohibición técnica universal de todo bot.

### La Información

- La sección `/lainformacion/` está incluida en [las URL de egIA](../data/url.txt). El [aviso de 20minutos](https://www.20minutos.es/documento/legal/) identifica a **Dixi Media Digital, S.L.** como titular y gestora de sus contenidos y dice que se rigen por condiciones propias.
- Comparte [robots.txt del dominio](https://www.20minutos.es/robots.txt). No se ha localizado y verificado aquí un aviso específico vigente para esa sección.
- **Decisión:** separar su procedencia y pedir confirmación a Dixi Media Digital. No extender sin más la conclusión contractual de 20minutos a todos sus artículos.

### Antena 3

- El [robots.txt de Antena 3](https://www.antena3.com/robots.txt) restringe rutas específicas; las reglas deben comprobarse por URL y agente.
- La [advertencia legal de Atresmedia](https://statics.atresmedia.com/atresplayer/assets/legal/legal.html), publicada para Atresplayer, declara una reserva expresa de Atresmedia y sus filiales respecto de **todos sus sitios web** para minería y entrenamiento de aprendizaje automático o IA. También exige autorización para usos de contenidos.
- **Decisión:** solicitar permiso a Atresmedia; verificar el aviso específico aplicable a antena3.com y si existe una reserva mecánica aplicable. La declaración de un portal del grupo es evidencia relevante, pero no sustituye esa comprobación.

### Público

- El [aviso legal, apartado 4](https://www.publico.es/info/aviso-legal.html), reserva derechos y prohíbe reproducción, distribución y comunicación pública sin autorización. No identifica expresamente una licencia para el RAG o FT en la sección examinada.
- Su [robots.txt](https://www.publico.es/robots.txt) establece `Crawl-delay: 5` para `*`, restringe rutas y recoge exclusiones específicas, incluidas algunas señaladas por derecho al olvido. `Crawl-delay` no es una directiva universalmente implementada: debe verificarse y respetarse operativamente.
- **Decisión:** negociar licencia o evaluar de forma específica la excepción de minería y sus límites. Una reserva general de copyright, por sí sola, no demuestra necesariamente un opt-out válido para cualquier uso de minería.

### ORAIN / EITB

- El [aviso específico de ORAIN](https://orain.eus/es/lege-oharra/) restringe la reproducción, publicación y creación de productos derivados sin autorización, salvo lo legalmente permitido; autoriza la visualización y carga para uso personal no comercial.
- El [robots.txt](https://orain.eus/robots.txt) restringe, entre otras, rutas técnicas y contenidos DRM, pero no identifica una regla general específica para FT.
- **Decisión:** solicitar a EITB MEDIA autorización para egIA; no confundir uso personal no comercial con un servicio para terceros.

### G24

- El [aviso de G24](https://www.g24.gal/aviso-legal-e-pol%C3%ADtica-de-privacidade), en condiciones de uso, exige permiso escrito para reproducción, tratamiento informático, distribución, comunicación y transformación; contempla lo legalmente permitido.
- El [robots.txt](https://www.g24.gal/robots.txt) indica `Crawl-delay: 10` y restringe ciertas rutas de búsqueda y administración.
- **Decisión:** solicitar a CRTVG autorización para ingesta y usos posteriores. Ser un medio público no convierte sus noticias en dominio público.

### Telecinco y Cuatro / Mediaset Infinity

- El [aviso legal de Mediaset](https://www.mediaset.es/legal.html), enlazado desde Telecinco y servido como PDF, identifica expresamente tanto telecinco.es como mediasetinfinity.es. Su sección «Contenidos» no autoriza reproducción, comunicación, distribución ni transformación sin consentimiento expreso de CONECTA5.
- Sus archivos [robots de Telecinco](https://www.telecinco.es/robots.txt) y [robots de Mediaset Infinity](https://www.mediasetinfinity.es/robots.txt) son distintos y limitan rutas y agentes. Su ausencia de una prohibición general de IA no constituye licencia.
- **Decisión:** solicitar autorización para ambos dominios y comprobar las condiciones particulares del servicio concreto y los derechos de agencias.

### RTVE

- El [aviso legal de RTVE](https://secure-embed.rtve.es/comunes/aviso_legal.html) reserva los derechos generales. Para el RSS ofrece una licencia no exclusiva con condiciones específicas: identificación «Información de rtve.es», enlace, título y sumario tal como se ofrecen, sin noticias completas y sin explotación económica; también prevé restricciones de cesión y retirada.
- El [robots.txt](https://www.rtve.es/robots.txt) restringe, entre otros, rutas de API y formatos de audio/vídeo, con algunas excepciones RSS.
- **Decisión:** estudiar el RSS como alternativa limitada y comprobar todas sus condiciones; pedir autorización separada para scraping de artículos completos, RAG, fragmentos generados o entrenamiento.

### El Correo

- Su [robots.txt](https://www.elcorreo.com/robots.txt) agrupa numerosos agentes bajo «IA TRAINING» y restringe `/`, salvo algunas rutas. Entre ellos hay agentes de búsqueda y de usuario, por lo que la etiqueta no debe entenderse como descripción exacta de cada finalidad.
- El [aviso del sitio de suscripciones](https://suscripciones.elcorreo.com/avisol.php) restringe la reproducción y los resúmenes comerciales sin autorización. No se ha verificado que ese documento regule íntegramente el sitio editorial principal.
- **Decisión:** pedir el aviso y licencia aplicables al dominio editorial; hasta entonces, no considerar autorizado el RAG ni el FT. Verificar el `User-Agent` real y cada ruta.

### El País

- El [aviso legal consultado](https://elpais.com/estaticos/aviso-legal/index.html), publicado bajo fecha de 2023, contiene una reserva expresa de reproducciones y usos por medios de lectura mecánica u otros adecuados, citando el artículo 67.3, y exige autorización para la explotación de contenidos. La página más reciente `/info/aviso-legal/` devolvió **403** al consultarla; no se ha podido contrastar íntegramente su versión actual.
- Su [robots.txt](https://elpais.com/robots.txt) bloquea diversos agentes de IA y otros rastreadores, cada uno según su regla.
- **Decisión:** solicitar licencia a [Prisa News Services](https://www.prisanewsservices.com/) y verificar condiciones vigentes y señales aplicables antes de ingerir o entrenar.

### El Mundo

- La [política de minería de datos](https://www.elmundo.es/registro/politica-mineria-datos.html) reserva expresamente la minería y prohíbe sin consentimiento previo escrito la extracción, almacenamiento y tratamiento automatizado y el uso para desarrollar o entrenar IA. Contempla una salvedad para la investigación científica cuando concurran los requisitos legales y una excepción limitada de indexación para buscadores públicos.
- Su [robots.txt](https://www.elmundo.es/robots.txt) restringe numerosos bots de IA, con excepciones para determinadas rutas comerciales.
- **Decisión:** egIA no debe presumir que es un buscador público dentro de esa excepción ni una entidad científica cualificada. Solicitar licencia o valoración jurídica antes de incorporar o reutilizar estos textos.

### La Razón

- El [robots.txt](https://www.larazon.es/robots.txt) bloquea varios agentes de IA, incluidos GPTBot y ClaudeBot, y permite expresamente Google-Extended. Cada regla es específica del agente: no equivale a una autorización general de entrenamiento.
- El [aviso de su web de suscripciones](https://ofertasuscripcion.larazon.es/aviso-legal-y-condiciones-de-uso) restringe reproducción y transformación sin autorización, pero su ámbito es esa web. El [aviso del dominio principal](https://www.larazon.es/aviso-legal/) consultado presenta principalmente una política de privacidad, no condiciones completas de propiedad intelectual.
- **Decisión:** confirmar las condiciones editoriales aplicables y negociar permisos; no extrapolar automáticamente las condiciones de suscripciones.

### elDiario.es

- Su [aviso legal, apartados 3.1–3.3](https://www.eldiario.es/aviso-legal-eldiario-es/) enlaza a [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/deed.es) y señala que sus contenidos publicados están bajo una licencia de atribución no comercial. Esa licencia permite compartir y adaptar dentro de su ámbito: requiere atribución adecuada, enlace a la licencia e indicar cambios; excluye usos con finalidad principalmente comercial.
- Hay que identificar artículo por artículo el contenido de agencias u otros titulares y comprobar licencias particulares. No se ha verificado que la licencia del editor cubra todo el material de terceros.
- El [robots.txt](https://www.eldiario.es/robots.txt) limita principalmente rutas técnicas y de usuario; no equivale a una licencia adicional.
- **Decisión:** la finalidad no comercial comunicada para egIA encaja, en principio, con la condición NC para el material efectivamente cubierto; la atribución y demás condiciones siguen siendo necesarias. Para el entrenamiento, analizar el tratamiento de las obras y la posible distribución o uso posterior del modelo, y comprobar otros derechos. Un futuro servicio comercial requiere otra base o licencia.

### OKDIARIO

- Su [aviso legal, apartados 3 y 7](https://okdiario.com/aviso-legal/), enlaza a [CC BY-NC 3.0 España](https://creativecommons.org/licenses/by-nc/3.0/es/) y describe usos no comerciales con atribución y enlace, exceptuando algunas fotos y vídeos. A la vez exige autorización previa para usos, menciona fines personales/educativos y establece limitaciones sobre recopilaciones y dossieres. Son formulaciones potencialmente contradictorias cuyo alcance debe aclarar el titular.
- El [robots.txt](https://okdiario.com/robots.txt) restringe determinadas rutas y agentes, sin que ello determine por sí solo los derechos de reutilización.
- **Decisión:** pedir aclaración escrita sobre la licencia aplicable, las obras de agencias, el RAG, FT y publicación. No asumir permiso comercial ni que todo artículo esté licenciado por OKDIARIO.

## Google Fact Check: fuente adicional

egIA consulta la API, no necesariamente las páginas completas de cada verificador: véase [la herramienta](../agent/tools/google_fact_check.py). Los [términos de Fact Check Tools](https://developers.google.com/fact-check/tools/api/terms) remiten para Claim Search a los [términos generales de las API de Google](https://developers.google.com/terms), que no transfieren derechos sobre el contenido y exigen respetar derechos de terceros, límites y normativa de privacidad.

**Decisión:** revisar las condiciones aplicables a almacenamiento, visualización y atribución de cada resultado y las de cada verificador si se reutiliza su contenido. Los términos de la API no conceden una licencia general para scrapear páginas enlazadas ni para entrenar con ellas. Analizar también el envío de consultas que puedan contener datos personales a Google.

## Marco jurídico relevante

1. **Minería de textos y datos.** El [artículo 67 del Real Decreto-ley 24/2021](https://www.boe.es/buscar/act.php?id=BOE-A-2021-17910#a6-9) regula reproducciones y extracciones de obras accesibles lícitamente para minería, conservación durante el tiempo necesario y reserva expresa de los titulares; también establece el régimen específico para organismos de investigación e instituciones responsables del patrimonio cultural con fines de investigación científica. La [Directiva (UE) 2019/790, artículos 3 y 4](https://eur-lex.europa.eu/eli/dir/2019/790/oj?locale=es), distingue ambos supuestos y menciona medios legibles por máquina para contenido en línea. Ser un proyecto educativo o no comercial no acredita por sí solo que egIA reúna los requisitos del régimen científico.
2. **Alcance de las reservas.** Un aviso legible por máquina, una regla de robots dirigida a un agente concreto y una reserva contractual no son necesariamente equivalentes. Su eficacia depende de su redacción, ámbito y del uso. Una reserva general de copyright tampoco demuestra automáticamente una reserva de minería adecuada; a la inversa, que robots no bloquee el agente no implica que no exista reserva en metadatos u otros medios.
3. **Prensa, citas y docencia.** El [texto refundido de la Ley de Propiedad Intelectual, artículos 32 y 129 bis](https://www.boe.es/buscar/act.php?id=BOE-A-1996-8930), regula, entre otras cuestiones, citas, ilustración educativa, agregación y derechos de editores de prensa. La finalidad docente declarada hace pertinente examinar el artículo 32: permite determinadas citas de obras divulgadas en una obra propia, en la medida justificada y con fuente y autor, y prevé otros supuestos para profesorado o instituciones que cumplan requisitos específicos. Esos límites no autorizan automáticamente la descarga masiva, el RAG público, el entrenamiento ni la entrega de artículos completos. Citar fuente y autor o utilizar fragmentos breves tampoco convierte automáticamente en lícita cualquier publicación o agregación. Enlaces e informaciones fácticas se valoran separadamente del texto protegido.
4. **IA.** El [Reglamento (UE) 2024/1689](https://eur-lex.europa.eu/eli/reg/2024/1689/oj?locale=es) contiene obligaciones distintas para proveedores y responsables del despliegue. El artículo 53 afecta a proveedores de modelos de IA de uso general, entre otras cosas en política de derechos de autor y resumen de entrenamiento; el artículo 50 contempla transparencia para determinados textos generados sobre asuntos de interés público y excepciones. Hay que determinar el papel concreto de egIA y la vigencia aplicable; no se atribuyen automáticamente todas las obligaciones del proveedor del modelo al usuario de un modelo ajeno.
5. **Datos personales.** Las noticias pueden contener datos identificativos o sensibles. El [RGPD](https://eur-lex.europa.eu/eli/reg/2016/679/oj?locale=es) exige una base jurídica adecuada, minimización, plazos, seguridad y atención a derechos. La publicación previa no elimina esas obligaciones; tratar categorías especiales requiere examinar además el artículo 9. Considerar información a interesados, solicitudes de supresión/rectificación y una evaluación de impacto si procede.

## Acciones recomendadas

1. **Antes de producción:** inventariar las copias existentes y su procedencia, incluyendo La Información y contenido de agencias; documentar licencias y el responsable jurídico. Suspender nuevas ingestas y FT de fuentes sin base acreditada hasta que se decida su tratamiento.
2. **Permisos por escrito:** pedir a cada titular cobertura para captura automatizada, almacenamiento y plazo, embeddings, RAG y paso de fragmentos al modelo, respuestas y citas, exposición de artículos o fragmentos, entrenamiento/evaluación, uso comercial o no comercial, distribución y derechos de terceros.
3. **Control técnico por fuente y artículo:** identificar el `User-Agent` real de Firecrawl; evaluar `robots.txt` y otras reservas antes de cada acceso relevante; respetar bloqueos y ritmos, sin eludir muros de pago ni medidas técnicas. Registrar URL, fecha, condiciones y versión de la licencia. Las excepciones legales deben ser aprobadas y documentadas, no inferidas de un `Allow`.
4. **Reducir exposición:** revisar el endpoint de detalle y los fragmentos de la API; desactivar la entrega de texto completo cuando no exista base suficiente, limitar y revisar los fragmentos, atribuir y enlazar cuando proceda, y evitar que el modelo reproduzca pasajes extensos. Una síntesis nueva puede reducir exposición, pero no subsana una ingesta sin base.
5. **Gestionar el ciclo de vida:** establecer conservación proporcionada, procedimientos de corrección y retirada que alcancen archivos, PostgreSQL, Elasticsearch, copias de seguridad y datasets, junto con un proceso para cambios de condiciones. Revisar la situación de los datos ya recopilados con asesoría jurídica antes de decidir su conservación o eliminación.
6. **Validar alternativas:** priorizar la licencia de elDiario.es para material propio bajo el uso no comercial declarado y el RSS de RTVE dentro de sus condiciones; negociar feeds o acuerdos con los restantes medios. Ninguna de estas opciones autoriza por sí sola el corpus completo ni todos los usos previstos.

## Límites de la investigación

Se han consultado los `robots.txt` de los 14 dominios de medios configurados y los documentos enlazados arriba. No se han comprobado todas las páginas individuales, metadatos HTTP, licencias de agencias, versiones históricas, acuerdos privados, identidades reales de los agentes ni el estado de producción. En El País la página legal más reciente devolvió 403; en El Correo y La Razón no se ha acreditado que los avisos de suscripciones rijan el sitio editorial. La sección La Información tiene titular y condiciones propios pendientes de confirmar. Estas lagunas impiden emitir una autorización concluyente.

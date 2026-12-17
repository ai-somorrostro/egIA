# Envío de logs de vLLM a Elasticsearch mediante Logstash

Este documento registra el despliegue realizado para enviar los logs de los
servicios vLLM del host GPU a Elasticsearch. No contiene contraseñas, claves
privadas ni el contenido de `.env`.

## Arquitectura desplegada

```text
vLLM y Filebeat (192.168.136.227)
    -> Beats sobre TLS, puerto 5045
Logstash (192.168.136.210)
    -> HTTPS, puerto 9200
Elasticsearch (192.168.136.209, 192.168.136.175, 192.168.136.167)
```

Filebeat etiqueta estos eventos con `source=egia-vllm`. Logstash los escribe
en el índice diario `egia-chatbot-logs-*`, junto con los eventos de consulta
de la API, que se distinguen con `source=egia-api`. Los demás eventos que
recibe el pipeline se mantienen en `metricbeat-egia-*`.

## Configuración de Logstash

Logstash 9.5.5 está instalado directamente en el host `192.168.136.210`, en
`/home/g1/servicios/logstash-9.5.5`. El servicio `logstash` se ejecuta con
systemd como el usuario `g1`; está habilitado al arranque y activo.

El pipeline registrado en `config/pipelines.yml` tiene el identificador
`services-metrics` y carga `config/services-metrics.conf`. Este conserva
Beats sin TLS en el puerto 5044 y HTTP en el 5050, y añade Beats con TLS en
el puerto 5045 para Filebeat. No se debe exponer el puerto 5044 ni el 5050 a
redes no confiables.

La configuración activa de Logstash se aplicó en la instalación del host
`.210`. No se sincronizó automáticamente con el archivo versionado
[`storage/elastic/logstash/services-metrics.conf`](../storage/elastic/logstash/services-metrics.conf):
la instancia usa el usuario `egia_logstash_writer`, rutas absolutas para sus
certificados y `manage_template => false`, mientras que el archivo del
repositorio conserva su propia configuración. Antes de reinstalar Logstash
desde el repositorio, hay que reconciliar ambas versiones.

El pipeline usa:

- La CA HTTP de Elasticsearch en
  `/home/g1/servicios/logstash-9.5.5/config/certs/es_ca.crt`, copiada desde
  `~/node3/config/certs/http_ca.crt`.
- El usuario dedicado `egia_logstash_writer`, con privilegios para escribir
  en `egia-chatbot-logs-*` y `metricbeat-egia-*`.
- El keystore de Logstash para `ES_PASSWORD`; no se guarda la contraseña en
  el pipeline.
- `manage_template => false` en las salidas a Elasticsearch.

El certificado del listener Beats está firmado por una CA local dedicada e
incluye `192.168.136.210` como IP SAN. El certificado del servidor y su clave
privada, `logstash-beats.crt` y `logstash-beats.key`, están en `config/certs/`
del directorio de Logstash. Solo `logstash-beats-ca.crt`, el certificado
público de esa CA, se copia al host GPU. Los certificados y las claves
privadas no se añaden al repositorio.

El keystore se creó sin cifrado. Su archivo tiene permisos `600`; esta
configuración depende de los permisos del sistema de archivos y de la
confianza en el usuario local que ejecuta Logstash.

UFW está inactivo en el host Logstash. No se activó ni se modificó el
cortafuegos del host. La conexión TLS desde el host GPU al puerto 5045 se
verificó correctamente; cualquier política de red adicional debe limitar el
acceso a ese puerto al host GPU `192.168.136.227`.

## Configuración del host GPU

Filebeat 9.5.5 se ejecuta como servicio del perfil Compose `log-shipping` en
el proyecto `egia-gpu`. La configuración de Compose está en
[`docker-compose.gpu.yml`](../docker-compose.gpu.yml) y la de Filebeat en
[`storage/elastic/filebeat/filebeat.yml`](../storage/elastic/filebeat/filebeat.yml).

Filebeat descubre contenedores Docker y solo recopila los servicios `vllm` y
`vllm-llm`, que llevan la etiqueta `egia_log_shipper=true`. Lee sus archivos
JSON bajo `/var/lib/docker/containers`, enriquece los eventos con metadatos de
Docker y mantiene una cola en disco de hasta 1 GB en el volumen
`egia_filebeat-data`.

El certificado público de la CA de Logstash está en
`/home/ibaig1/certs/logstash-ca.crt`. En el `.env` local del host GPU se
configuraron las variables `LOGSTASH_BEATS_HOST`,
`LOGSTASH_CA_CERT_PATH` y `FILEBEAT_VERSION`. No se deben copiar los valores
locales de `.env` al repositorio ni compartirlos.

El socket de Docker se monta para el descubrimiento y enriquecimiento de
contenedores. Aunque el montaje es de solo lectura, el socket permite acceso
amplio a la API de Docker; ejecuta Filebeat solo en un host de confianza.
Los logs de vLLM no se redactan y podrían contener datos sensibles. Revisa
qué registran los servicios antes de habilitar el envío.

Para comprobar y operar el perfil desde el checkout desplegado:

```bash
sudo docker compose -p egia-gpu --profile log-shipping \
  -f docker-compose.gpu.yml ps

sudo docker compose -p egia-gpu --profile log-shipping \
  -f docker-compose.gpu.yml logs --tail=100 filebeat
```

El arranque con `--force-recreate vllm vllm-llm filebeat` aplica las etiquetas
a contenedores vLLM existentes, pero interrumpe la inferencia y vuelve a
iniciar los modelos. En la comprobación previa, Compose mostraba una ruta de
configuración bajo `/home/nicog1/egIA`; la actualización se ejecutó desde
`/home/ibaig1/repo/egIA`. Conviene mantener una única ruta de checkout
operativa y revisar `docker compose ls --all` si se cambia.

## Validación y estado

Se comprobó lo siguiente durante el despliegue:

- La prueba de configuración de Logstash terminó con `Configuration OK`.
- Logstash se conectó a Elasticsearch con TLS; una comprobación HTTPS sin
  credenciales devolvió `401` en los tres nodos, como se esperaba.
- El servicio Logstash quedó activo y habilitado, con listeners en los
  puertos 5044, 5045 y 5050.
- Desde el host GPU, la conexión TLS a `192.168.136.210:5045` terminó con
  `Verification: OK`.
- Filebeat estableció conexión con Logstash, leyó logs vLLM y registró
  eventos confirmados por su salida. Hubo dos errores transitorios de
  `connection reset by peer`; Filebeat se reconectó y volvió a confirmar
  eventos.
- En la captura de estado, `vllm` estaba saludable y `vllm-llm` seguía en
  estado `health: starting`.

La confirmación final de que los documentos están indexados debe hacerse en
Kibana Dev Tools:

```http
GET egia-chatbot-logs-*/_count
{
  "query": {
    "match": {
      "source": "egia-vllm"
    }
  }
}
```

Un recuento mayor que cero confirma que hay logs de vLLM en Elasticsearch.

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

En `kibana-logstash` se aplicaron manualmente estos cambios:

- Se copió la CA HTTP de Elasticsearch desde `~/node3/config/certs/http_ca.crt`
  a `/home/g1/servicios/logstash-9.5.5/config/certs/es_ca.crt`.
- Se creó una CA dedicada para Beats y un certificado de servidor con
  `192.168.136.210` como IP SAN. La clave y el certificado del servidor
  (`logstash-beats.key` y `logstash-beats.crt`) permanecen en
  `config/certs/`; solo el certificado público `logstash-beats-ca.crt` se
  copió al host GPU.
- Se configuró el listener Beats TLS en el puerto 5045, conservando los
  listeners existentes en 5044 y 5050.
- Se creó el usuario Elasticsearch `egia_logstash_writer` con permisos de
  escritura para `egia-chatbot-logs-*` y `metricbeat-egia-*`. `ES_PASSWORD`
  se guardó en el keystore de Logstash y no en el pipeline; el keystore no
  tiene contraseña y el archivo está protegido con permisos `600`.
- Se registró el pipeline `services-metrics`, se validó con
  `--config.test_and_exit` (`Configuration OK`) y se habilitó el servicio
  `logstash` de systemd.

El pipeline envía a Elasticsearch por HTTPS usando la CA indicada y
`manage_template => false`. Los certificados, las claves privadas y el
keystore no se guardan en el repositorio. UFW estaba inactivo y no se cambió;
la conexión TLS desde el host GPU al puerto 5045 se verificó correctamente.
Si se aplican reglas de red, limita ese puerto al host GPU
`192.168.136.227`.

La configuración activa se instaló inicialmente de forma manual. El árbol de
trabajo contiene ahora [`services-metrics.conf`](../storage/elastic/logstash/services-metrics.conf),
[`pipelines.yml`](../storage/elastic/logstash/pipelines.yml) y
[`logstash.service`](../storage/elastic/systemd/logstash.service) para
mantener esos ajustes en la estructura del proyecto. Esos archivos
aún no se han instalado en el host; la unidad define las rutas de los
certificados mediante variables de entorno. Al sincronizarlos, conserva los
certificados y el keystore existentes fuera de Git.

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

## Arrancar, apagar y comprobar el envío

Arranca primero Logstash en `kibana-logstash` y después Filebeat en el host GPU.
Los comandos de Filebeat se ejecutan desde el checkout `/home/ibaig1/repo/egIA`;
arrancarlo o apagarlo no detiene los servicios vLLM.

### Arrancar

En `kibana-logstash`:

```bash
sudo systemctl start logstash
```

En el host GPU:

```bash
cd /home/ibaig1/repo/egIA
sudo docker compose -p egia-gpu --profile log-shipping -f docker-compose.gpu.yml up -d filebeat
```

### Apagar

En el host GPU, detén primero la recolección:

```bash
cd /home/ibaig1/repo/egIA
sudo docker compose -p egia-gpu --profile log-shipping -f docker-compose.gpu.yml stop filebeat
```

Después, si también quieres apagar el receptor, ejecuta en `kibana-logstash`:

```bash
sudo systemctl stop logstash
```

### Comprobar

En el host GPU:

```bash
cd /home/ibaig1/repo/egIA
sudo docker compose -p egia-gpu --profile log-shipping -f docker-compose.gpu.yml ps filebeat
sudo docker compose -p egia-gpu --profile log-shipping -f docker-compose.gpu.yml logs --tail=100 filebeat
```

En `kibana-logstash`:

```bash
sudo systemctl status logstash --no-pager
sudo ss -ltnp | grep -E ':(5044|5045|5050)([[:space:]]|$)'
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
- La consulta `_count` en Kibana Dev Tools se ejecutó correctamente y
  confirmó documentos con `source=egia-vllm`. El recuento exacto no quedó
  registrado aquí.

Para repetir la comprobación en Kibana Dev Tools:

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

La consulta filtra los documentos de vLLM dentro del índice diario compartido
`egia-chatbot-logs-*`.

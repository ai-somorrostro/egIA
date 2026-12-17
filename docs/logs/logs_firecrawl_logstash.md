# Envío de logs de Firecrawl a Elasticsearch mediante Logstash

Este flujo envía únicamente los logs de `firecrawl-api` desde el host de
ingesta a Logstash. No modifica los demás servicios del proyecto Compose ni el
pipeline `services-metrics`.

## Flujo

```text
firecrawl-api en el host de ingesta
    -> Docker syslog sobre TCP/TLS, puerto 6514
rsyslog en 192.168.136.210
    -> /var/log/egia/firecrawl.log
Logstash, pipeline firecrawl-logs
    -> Elasticsearch, índice egia-chatbot-logs-*
```

El host de ingesta usa actualmente `192.168.136.234` como dirección de origen
hacia Logstash. rsyslog limita el enrutamiento a esa IP y al tag
`egia-firecrawl`. El certificado CA público se instala en el host de ingesta;
la clave privada del certificado servidor permanece en Logstash.

El archivo de Logstash se lee con un `sincedb` persistente en
`/home/g1/servicios/logstash-9.5.5/data/.sincedb-firecrawl`. El filtro extrae
los campos de los logs Firecrawl y elimina los códigos de color ANSI de logger
y nivel. Los eventos se distinguen con `source=egia-firecrawl` y se envían al
índice diario existente para reutilizar los permisos del usuario
`egia_logstash_writer`.

## Instalar la configuración

Desde el checkout del repositorio en el host de ingesta:

```bash
scp storage/elastic/logstash/firecrawl-logs.conf \
  g1@192.168.136.210:/home/g1/servicios/logstash-9.5.5/config/firecrawl-logs.conf
scp storage/elastic/logstash/pipelines.yml \
  g1@192.168.136.210:/home/g1/servicios/logstash-9.5.5/config/pipelines.yml.new
```

En `192.168.136.210`, revisa que `pipelines.yml.new` conserve todos los
pipelines activos. Después instala el registro y el archivo de configuración
con el propietario `g1`, valida Logstash antes de reiniciarlo:

```bash
sudo install -o g1 -g g1 -m 0640 \
  /home/g1/servicios/logstash-9.5.5/config/pipelines.yml.new \
  /home/g1/servicios/logstash-9.5.5/config/pipelines.yml
sudo -u g1 env \
  ES_CA_CERT_PATH=/home/g1/servicios/logstash-9.5.5/config/certs/es_ca.crt \
  LOGSTASH_BEATS_TLS_CERTIFICATE=/home/g1/servicios/logstash-9.5.5/config/certs/logstash-beats.crt \
  LOGSTASH_BEATS_TLS_KEY=/home/g1/servicios/logstash-9.5.5/config/certs/logstash-beats.key \
  /home/g1/servicios/logstash-9.5.5/bin/logstash \
  --path.settings /home/g1/servicios/logstash-9.5.5/config \
  --config.test_and_exit
```

Solo si la validación termina correctamente, reinicia Logstash:

```bash
sudo systemctl restart logstash
sudo systemctl is-active logstash
```

## Verificar

En `192.168.136.210`, confirma que rsyslog recibe logs:

```bash
sudo tail -n 20 /var/log/egia/firecrawl.log
```

El usuario `g1` de Logstash debe poder leer el archivo. Si el archivo existente
no tiene el grupo `g1`, corrige sus permisos en `192.168.136.210`:

```bash
sudo chown syslog:g1 /var/log/egia/firecrawl.log
sudo chmod 0640 /var/log/egia/firecrawl.log
sudo -u g1 test -r /var/log/egia/firecrawl.log && echo "log readable"
```

En Kibana Dev Tools, busca eventos recientes:

```http
GET egia-chatbot-logs-*/_search
{
  "size": 10,
  "sort": [
    { "@timestamp": "desc" }
  ],
  "query": {
    "match": {
      "source": "egia-firecrawl"
    }
  }
}
```

Revisa y redacta datos sensibles antes de compartir cualquier línea de log.

# Flujo de logs y monitorización

## Logs de Firecrawl

`firecrawl-api` en el host de ingesta envía sus logs mediante el driver syslog
de Docker, sobre TCP/TLS en el puerto `6514`, a rsyslog en
`192.168.136.210`. La conexión usa actualmente `192.168.136.234` como IP de
origen. rsyslog acepta el tag `egia-firecrawl` y escribe los mensajes en
`/var/log/egia/firecrawl.log`.

El pipeline independiente `firecrawl-logs` de Logstash lee ese archivo con un
`sincedb` persistente, parsea los campos y limpia los códigos ANSI. Después
envía los eventos por HTTPS a Elasticsearch (`192.168.136.209`,
`192.168.136.175` y `192.168.136.167`), al índice diario
`egia-chatbot-logs-*`. En Kibana se distinguen con `source=egia-firecrawl`.

## Logs de vLLM

Filebeat en el host GPU lee los logs Docker de `vllm` y `vllm-llm`, los
enriquece con metadatos de contenedor y los envía por Beats con TLS (puerto
`5045`) a Logstash en `192.168.136.210`. El pipeline `services-metrics` los
envía a Elasticsearch al mismo índice diario `egia-chatbot-logs-*`, con
`source=egia-vllm`.

## Métricas de GPU

El servicio de usuario `egia-gpu-metrics.service` ejecuta el recolector de
`nvidia-smi` en `clusteregia` cada 30 segundos y escribe las muestras
directamente en Elasticsearch, en `egia-gpu-metrics`. Este flujo es
independiente de Logstash y de los pipelines de logs.

## Guías

- [Logs de vLLM a Logstash](./logs_vllm_logstash.md)
- [Logs de Firecrawl a Logstash](./logs_firecrawl_logstash.md)
- [Activar y comprobar la monitorización GPU](./resumen-monitorizacion-gpu.md)

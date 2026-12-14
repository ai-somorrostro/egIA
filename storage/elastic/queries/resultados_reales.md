# Informe de ejecución de consultas Elasticsearch (`egIA`)

- **Índice consultado:** `egia-articles-chunks`
- **Generado:** 2026-12-10 22:19:35 UTC
- **Consultas ejecutadas:** 6

## `Q1_bool_completa`

- **Pregunta:** ¿Qué noticias recientes de El País, elDiario.es, RTVE o 20minutos tratan sobre vivienda (priorizando alquiler o desalojo en el titular), excluyendo opinión?
- **Técnicas:** `bool.must`, `bool.should`, `bool.filter`, `bool.must_not`, `boost`, `_source`
- **Optimización:** Usa filter para media y rango de fechas (sin calcular _score y aprovechando la caché de bitsets de ES) y excluye embedding en _source.
- **Latencia (`took`):** 217 ms | **Total hits:** 539
- **Interpretación:** Búsqueda bool filtrada sin opinión: 539 fragmentos coincidentes en 217 ms; se muestran los 5 principales (medios en muestra: 20minutos).

**Muestra de resultados:**

1. **[20minutos]** El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya (`2026-11-15T23:00:00+00:00`, score=19.28713)
2. **[20minutos]** El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya (`2026-11-15T23:00:00+00:00`, score=19.25439)
3. **[20minutos]** El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya (`2026-11-15T23:00:00+00:00`, score=18.44257)

## `Q2_fuzzy_highlight`

- **Pregunta:** ¿Qué noticias coinciden con términos escritos con erratas (p. ej. 'inflaccion') mostrando los fragmentos exactos resaltados?
- **Técnicas:** `multi_match`, `fuzziness:AUTO`, `prefix_length`, `highlight`, `_source`
- **Optimización:** Fija prefix_length=1 y max_expansions=50 para acotar el coste de autómata difuso y excluye embedding en _source.
- **Latencia (`took`):** 648 ms | **Total hits:** 497
- **Interpretación:** Búsqueda difusa con resaltado: 497 fragmentos coincidentes en 648 ms; se muestran los 5 principales (medios en muestra: 20minutos, larazon). 5 muestras incluyen fragmentos resaltados.

**Muestra de resultados:**

1. **[larazon]** De la hipoteca a la gasolinera: la inflación, una mochila que cada día pesa más (`2026-11-30T09:53:39+00:00`, score=13.498259)
   - Fragmento resaltado: De la hipoteca a la gasolinera: la **inflación**, una mochila que cada día pesa más
2. **[20minutos]** Inflación y ahorro: cómo proteger el valor de nuestro dinero a largo plazo (`2026-11-27T10:13:05+00:00`, score=12.880311)
   - Fragmento resaltado: **Inflación** y ahorro: cómo proteger el valor de nuestro dinero a largo plazo
3. **[20minutos]** Inflación y ahorro: cómo proteger el valor de nuestro dinero a largo plazo (`2026-11-27T10:13:05+00:00`, score=12.880311)
   - Fragmento resaltado: **Inflación** y ahorro: cómo proteger el valor de nuestro dinero a largo plazo

## `Q3_phrase_slop`

- **Pregunta:** ¿Qué medios publican menciones próximas a 'salario mínimo interprofesional' aunque existan palabras intercaladas?
- **Técnicas:** `match_phrase`, `slop`, `highlight`, `_source`
- **Optimización:** Acota slop=3 sobre chunk_text analizado con spanish para equilibrar recall y latencia sin recorrer el campo vector.
- **Latencia (`took`):** 60 ms | **Total hits:** 27
- **Interpretación:** Frase con proximidad (match_phrase + slop): 27 fragmentos coincidentes en 60 ms; se muestran los 5 principales (medios en muestra: elcorreo, larazon, okdiario).

**Muestra de resultados:**

1. **[larazon]** Hacienda modifica cuánto puede embargarte de la nómina a partir de 2027: esta es la cantidad que pueden retenerte según tus ingresos (`2026-12-07T15:40:53+00:00`, score=22.149538)
   - Fragmento resaltado: En concreto, los ingresos que no superen el **salario mínimo interprofesional** son, por regla general, inembargables.

¿Cuánto dinero queda protegido frente a un embargo?
2. **[elcorreo]** Los parados que cobrarán el subsidio para mayores de 52 años hasta los 67 (`2026-12-08T15:01:30+00:00`, score=19.50492)
   - Fragmento resaltado: agotamiento de la prestación contributiva o el de cotizaciones insuficientes es que, en este caso, el SEPE aporta a la base de cotización por jubilación el 125% sobre el **Salario Mínimo Interprofesional**
3. **[okdiario]** El alza del SMI amenaza a miles de empresas de limpieza por el rechazo de Hacienda a adaptar los contratos públicos al IPC (`2026-12-09T04:45:38+00:00`, score=19.25518)
   - Fragmento resaltado: **SALARIO MÍNIMO INTERPROFESIONAL**

La patronal advierte de que la subida del SMI amenaza a unas 20.000 empresas del sector

Un operario de limpieza.

## `Q4_aggs_media_topic`

- **Pregunta:** ¿Cuántos artículos únicos y fragmentos aporta cada medio por temática, y cuál es la longitud media de sus fragmentos?
- **Técnicas:** `size:0`, `aggs.terms`, `sub-aggs`, `cardinality`, `avg`, `stats`
- **Optimización:** Usa size=0 para no serializar hits innecesarios cuando solo interesan métricas y cardinality sobre article_id para contar noticias reales y no solo chunks.
- **Latencia (`took`):** 78 ms | **Total hits:** 21905
- **Interpretación:** Agregación medio->temática sobre 21905 chunks en 78 ms: 14 medios activos; lidera 'larazon' con 1548 artículos únicos (3852 fragmentos, media 225.1 palabras/fragmento).

**Resumen de agregaciones (top buckets):**

```json
[
  {
    "media": "larazon",
    "chunks": 3852,
    "unique_articles": 1548,
    "avg_word_count": 225.1,
    "top_topics": [
      {
        "topic": "politica_nacional",
        "chunks": 1735,
        "unique_articles": 747,
        "avg_words": 220.1
      },
      {
        "topic": "economia",
        "chunks": 740,
        "unique_articles": 282,
        "avg_words": 226.2
      },
      {
        "topic": "sociedad",
        "chunks": 699,
        "unique_articles": 272,
        "avg_words": 229.1
      }
    ]
  },
  {
    "media": "20minutos",
    "chunks": 2955,
    "unique_articles": 1076,
    "avg_word_count": 226.0,
    "top_topics": [
      {
        "topic": "politica_nacional",
        "chunks": 1295,
        "unique_articles": 556,
        "avg_words": 213.2
      },
      {
        "topic": "economia",
        "chunks": 581,
        "unique_articles": 173,
        "avg_words": 234.1
      },
      {
        "topic": "sociedad",
        "chunks": 488,
        "unique_articles": 151,
        "avg_words": 237.6
      }
    ]
  },
  {
    "media": "okdiario",
    "chunks": 2303,
    "unique_articles": 765,
    "avg_word_count": 235.6,
    "top_topics": [
      {
        "topic": "politica_nacional",
        "chunks": 943,
        "unique_articles": 359,
        "avg_words": 229.1
      },
      {
        "topic": "economia",
        "chunks": 542,
        "unique_articles": 167,
        "avg_words": 239.4
      },
      {
        "topic": "ciencia_tecnologia",
        "chunks": 376,
        "unique_articles": 96,
        "avg_words": 247.1
      }
    ]
  },
  {
    "media": "antena3",
    "chunks": 1369,
    "unique_articles": 651,
    "avg_word_count": 201.7,
    "top_topics": [
      {
        "topic": "politica_nacional",
        "chunks": 529,
        "unique_articles": 369,
        "avg_words": 145.0
      },
      {
        "topic": "sociedad",
        "chunks": 339,
        "unique_articles": 100,
        "avg_words": 247.6
      },
      {
        "topic": "economia",
        "chunks": 221,
        "unique_articles": 105,
        "avg_words": 205.2
      }
    ]
  },
  {
    "media": "eldiario",
    "chunks": 1838,
    "unique_articles": 564,
    "avg_word_count": 236.2,
    "top_topics": [
      {
        "topic": "politica_nacional",
        "chunks": 894,
        "unique_articles": 297,
        "avg_words": 232.9
      },
      {
        "topic": "sociedad",
        "chunks": 287,
        "unique_articles": 77,
        "avg_words": 235.2
      },
      {
        "topic": "economia",
        "chunks": 236,
        "unique_articles": 61,
        "avg_words": 242.4
      }
    ]
  }
]
```

## `Q5_aggs_daily_media`

- **Pregunta:** ¿Cómo ha evolucionado el volumen diario de noticias únicas publicadas por cada medio en los últimos 14 días?
- **Técnicas:** `bool.filter`, `date_histogram`, `sub-aggs.terms`, `cardinality`, `size:0`
- **Optimización:** Acota la ventana temporal con range en filter antes de agregar y fija size=0 y min_doc_count=1.
- **Latencia (`took`):** 36 ms | **Total hits:** 20489
- **Interpretación:** Serie diaria sobre 20489 chunks en 36 ms: 15 días con actividad; día más reciente (2026-12-10): 737 artículos únicos (2198 fragmentos).

**Resumen de agregaciones (top buckets):**

```json
[
  {
    "date": "2026-12-10",
    "chunks": 2198,
    "unique_articles": 737,
    "top_media": [
      {
        "media": "larazon",
        "chunks": 476,
        "unique_articles": 165
      },
      {
        "media": "20minutos",
        "chunks": 301,
        "unique_articles": 105
      },
      {
        "media": "okdiario",
        "chunks": 284,
        "unique_articles": 83
      },
      {
        "media": "eldiario",
        "chunks": 258,
        "unique_articles": 81
      },
      {
        "media": "telecinco",
        "chunks": 140,
        "unique_articles": 44
      }
    ]
  },
  {
    "date": "2026-12-09",
    "chunks": 2648,
    "unique_articles": 913,
    "top_media": [
      {
        "media": "larazon",
        "chunks": 590,
        "unique_articles": 225
      },
      {
        "media": "20minutos",
        "chunks": 383,
        "unique_articles": 124
      },
      {
        "media": "okdiario",
        "chunks": 269,
        "unique_articles": 77
      },
      {
        "media": "elpais",
        "chunks": 224,
        "unique_articles": 56
      },
      {
        "media": "eldiario",
        "chunks": 222,
        "unique_articles": 82
      }
    ]
  },
  {
    "date": "2026-12-08",
    "chunks": 1779,
    "unique_articles": 584,
    "top_media": [
      {
        "media": "larazon",
        "chunks": 410,
        "unique_articles": 149
      },
      {
        "media": "20minutos",
        "chunks": 239,
        "unique_articles": 79
      },
      {
        "media": "elpais",
        "chunks": 205,
        "unique_articles": 50
      },
      {
        "media": "okdiario",
        "chunks": 172,
        "unique_articles": 54
      },
      {
        "media": "elcorreo",
        "chunks": 165,
        "unique_articles": 56
      }
    ]
  },
  {
    "date": "2026-12-07",
    "chunks": 1735,
    "unique_articles": 578,
    "top_media": [
      {
        "media": "larazon",
        "chunks": 416,
        "unique_articles": 152
      },
      {
        "media": "20minutos",
        "chunks": 223,
        "unique_articles": 68
      },
      {
        "media": "okdiario",
        "chunks": 199,
        "unique_articles": 57
      },
      {
        "media": "elcorreo",
        "chunks": 149,
        "unique_articles": 52
      },
      {
        "media": "elpais",
        "chunks": 132,
        "unique_articles": 30
      }
    ]
  },
  {
    "date": "2026-12-06",
    "chunks": 1743,
    "unique_articles": 727,
    "top_media": [
      {
        "media": "larazon",
        "chunks": 318,
        "unique_articles": 171
      },
      {
        "media": "20minutos",
        "chunks": 260,
        "unique_articles": 113
      },
      {
        "media": "elpais",
        "chunks": 246,
        "unique_articles": 66
      },
      {
        "media": "okdiario",
        "chunks": 177,
        "unique_articles": 62
      },
      {
        "media": "elmundo",
        "chunks": 156,
        "unique_articles": 65
      }
    ]
  }
]
```

## `Q6_text_paginated_optimized`

- **Pregunta:** ¿Cómo paginar de forma estable noticias sobre 'inteligencia artificial' ordenando por fecha sin transferir los vectores de 1024 dimensiones?
- **Técnicas:** `multi_match`, `_source.includes/excludes`, `sort`, `from/size`, `search_after`
- **Optimización:** Excluye embedding y chunk_text del _source devuelto y usa desempate único (published_at desc + chunk_id asc) compatible con search_after.
- **Latencia (`took`):** 12 ms | **Total hits:** 859
- **Interpretación:** Búsqueda paginada sin vector: 859 fragmentos coincidentes en 12 ms; se muestran los 5 principales (medios en muestra: 20minutos, elcorreo, larazon, okdiario). Cursor search_after para página siguiente: [1796916362000, '81446ddb23063fdc:0'].

**Muestra de resultados:**

1. **[okdiario]** El menú de Navidad con IA, de la lista de la compra a la hora exacta de encender el horno (`2026-12-10T16:00:07+00:00`, score=None)
2. **[larazon]** ChatGPT arrasa: es líder en España con 19,5 millones de usuarios, a gran distancia de Gemini (`2026-12-10T15:59:54+00:00`, score=None)
3. **[elcorreo]** Estos son los seis carteles finalistas que optan a ser la imagen de los Carnavales de Bilbao 2027 (`2026-12-10T15:35:02+00:00`, score=None)

# Informe del benchmark de embeddings

- Ejecución: `20261202T075900Z`
- Instantánea: `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`
- Comparación completa: **sí**
- Estado: `complete`
- Artículos: 103; consultas: 4

Los juicios `ai_reviewed` son resultados de revisión automática, no gold humano. Las métricas comparativas usan solo consultas de `evaluation`; `calibration` se reserva para ajustar el umbral. Se separan por estado de revisión y las parejas `unreviewed` no se interpretan como negativas.

## Procedencia de revisión

- `human_reviewed`: 10 juicios; 0 con procedencia registrada y 10 sin ella.
- `ai_reviewed`: 402 juicios; 402 con procedencia registrada y 0 sin ella.
- `unreviewed`: 0 juicios; 0 con procedencia registrada y 0 sin ella.

Revisiones automáticas registradas:
- Copilot SDK in VS Code; modelo not exposed in session metadata; instrucción `corpus-fulltext-review-v1` (SHA-256 `28ad4cff99acbe7ed0fd71fa70456941e0dc8b98323f04a46f8848f950c5c65f`); instantánea `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`; 36 juicios.
- Copilot SDK in VS Code; modelo not exposed in session metadata; instrucción `corpus-fulltext-review-v1` (SHA-256 `28ad4cff99acbe7ed0fd71fa70456941e0dc8b98323f04a46f8848f950c5c65f`); instantánea `sha256:f467409c671254ba32654fd86a2194e95e515cc2368552c717710a7cc95686ab`; 206 juicios.
- Copilot SDK in VS Code (asistente delegado 19-39); modelo not exposed in session metadata; instrucción `delegated-fulltext-review-v1` (SHA-256 `c91549561764f2d13bc79ff82d6cfc2ad1c8c5ff0e5c0665814790baab140321`); instantánea `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`; 39 juicios.
- Copilot SDK in VS Code (asistente delegado 40-60); modelo not exposed in session metadata; instrucción `delegated-fulltext-review-v1-r1` (SHA-256 `4bddcef9b091f44d49b1bc26fa1cccb888ab03a9a878c741c798fb561afa9386`); instantánea `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`; 39 juicios.
- Copilot SDK in VS Code (asistente delegado 61-81); modelo not exposed in session metadata; instrucción `delegated-fulltext-review-v1` (SHA-256 `7b04d5c2f17de7a3fd9e3142a0f2a32b9548405e0cefc3167da9f172d8e702ad`); instantánea `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`; 40 juicios.
- Copilot SDK in VS Code (asistente delegado 82-102); modelo not exposed in session metadata; instrucción `delegated-fulltext-review-v1` (SHA-256 `855d867302be2bf07439230efabcd90bf8699ffd89f4147f31b0855a2a2ff076`); instantánea `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`; 42 juicios.

La falta de procedencia por juicio humano refleja los metadatos disponibles en el conjunto; no se atribuye una procedencia que no esté registrada.

## Modelos

| Modelo | Estado | Revisión | Runtime / precisión | Carga (s) | Indexación (s) | Consulta media (s) | VRAM pico (MiB) | Umbral |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| nomic | completo | `1066b6599d09` | transformers 4.44.2 / torch.float32 | 20.99 | 7.24 | 0.0587 | 2583 | 0.697443 |
| f2llm | completo | `2f1beedbb8dc` | transformers 5.20.0 / torch.bfloat16 | 145.51 | 24.91 | 0.0567 | 15859 | 0.775727 |
| nemotron | completo | `781e779ee4ca` | vllm 0.32.0 / bfloat16 | 313.10 | 14.50 | 0.0190 | 17683 | 0.779421 |
| harrier | completo | `848ea1b5d15e` | llama.cpp aa631e031e8043809cc9e79ad0a1488dcd80c4db HTTP embedding server / Q6_K | 215.41 | 121.15 | 0.0765 | 34065 | 0.737279 |

## Métricas

### nomic

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 1.0000 | 1.0000 | 1.0000 | 0.8772 |
| ai_reviewed | 0.971 | 2 | 0.4000 | 1.0000 | 0.5833 | 0.6690 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.5000 | 0.5000 | 1.0000 | 0.6131 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.5000 | 0.5000 | 1.0000 | 0.6131 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.697443.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:5d662652fc5e1cf3a04b06e7e9646a5da17ff5f83aaa8c6028360e37e9f31585` (2026-11-16; 20minutos/El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya.md); coseno=0.698697.
  - human_reviewed: 6 parejas; 2 relevantes; Recall@5=0.5000; RR=1.0000; artículo más reciente recuperado=True.
  - ai_reviewed: 97 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 5 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

### f2llm

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 1.0000 | 1.0000 | 1.0000 | 0.9197 |
| ai_reviewed | 0.971 | 2 | 0.9000 | 1.0000 | 0.6000 | 0.6882 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.775727.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 6 parejas; 2 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - ai_reviewed: 97 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 5 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

### nemotron

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| ai_reviewed | 0.971 | 2 | 1.0000 | 1.0000 | 0.6000 | 0.6934 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.779421.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 6 parejas; 2 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - ai_reviewed: 97 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 5 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

### harrier

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 1.0000 | 1.0000 | 1.0000 | 0.9197 |
| ai_reviewed | 0.971 | 2 | 0.4000 | 1.0000 | 0.5714 | 0.6546 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.029 | 1 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| ai_reviewed | 0.971 | 2 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.737279.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 6 parejas; 2 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - ai_reviewed: 97 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 5 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

## Limitaciones

- El conjunto es pequeño y combina juicios humanos con revisión automática; no se deben mezclar como una única referencia gold.
- La calibración optimiza F1 micro sobre los pares revisados de acontecimientos de calibración; su tamaño limita la generalización.
- La diversidad lexical es un proxy textual, no una evaluación de enfoques editoriales.
- La memoria GPU es un máximo muestreado cada 0,5 segundos; no equivale a una medida de pico exacta.
- Los vectores se agregan por artículo mediante el máximo coseno de sus fragmentos.

# Informe del benchmark de embeddings

## Publication

Este archivo conserva el informe de la ejecución ampliada. Solo se publica
el Markdown: los JSON por modelo y `run.json` siguen fuera del repositorio, en
`/tmp/egia-embedding-benchmark-ai-only/`. Esa ruta es temporal y local, no una
ubicación compartida ni evidencia incluida en un clon.

Las [consultas](../../evaluation/dataset/queries.json) y la
[matriz AI-only](../../evaluation/dataset/judgments-ai.json) sí están versionadas.
Este informe corresponde a la ampliación; el
[informe anterior](../../evaluation/results/20261202T075900Z/report.md)
conserva la comparación histórica con menos consultas.

Los informes de generación son independientes:
[comparación inicial](llm-initial-20261207.md) y
[piloto ampliado](llm-expanded-20261207.md).

## Run

- Ejecución: `20261202T112322Z`
- Instantánea: `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`
- Comparación completa: **sí**
- Candidatos de embeddings completos: **sí**
- Estado: `complete`
- Artículos: 103; consultas: 15
- Consultas y acontecimientos: 5 / 5 en calibración; 10 / 10 en evaluación.
- Matriz AI-only: `complete`; 1545/1545 parejas revisadas (100.0%).
- Juez: Qwen/Qwen3-8B-GGUF@6cfbfc7d8ab95bf485c79fcc40be60930d5b4c8c; instrucción `fulltext-review-v5` (SHA-256 `bc86b990d34977a89feacae9c49ed6fab133f54e734446ca4d8e79594e473bd1`).

Los juicios `ai_reviewed` son resultados de revisión automática, no gold humano. Las métricas comparativas usan solo consultas de `evaluation`; `calibration` se reserva para ajustar el umbral. Se separan por estado de revisión y las parejas `unreviewed` no se interpretan como negativas.

## Procedencia de revisión

- `human_reviewed`: 0 juicios; 0 con procedencia registrada y 0 sin ella.
- `ai_reviewed`: 1545 juicios; 1545 con procedencia registrada y 0 sin ella.
- `unreviewed`: 0 juicios; 0 con procedencia registrada y 0 sin ella.

Revisiones automáticas registradas:
- llama.cpp local; modelo Qwen/Qwen3-8B-GGUF@6cfbfc7d8ab95bf485c79fcc40be60930d5b4c8c; instrucción `fulltext-review-v5` (SHA-256 `bc86b990d34977a89feacae9c49ed6fab133f54e734446ca4d8e79594e473bd1`); instantánea `sha256:e6e081c80ff5881d8cc209cbe4fdf6bcd14d455296510ae9fad02ff6cffa3439`; 1545 juicios.

La falta de procedencia por juicio humano refleja los metadatos disponibles en el conjunto; no se atribuye una procedencia que no esté registrada.

## Modelos

| Modelo | Estado | Revisión | Runtime / precisión | Carga (s) | Indexación (s) | Consulta media (s) | VRAM pico (MiB) | Umbral |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| nomic | completo | `1066b6599d09` | transformers 4.44.2 / torch.float32 | 18.76 | 7.68 | 0.0281 | 2583 | 0.624476 |
| f2llm | completo | `2f1beedbb8dc` | transformers 5.20.0 / torch.bfloat16 | 137.18 | 25.36 | 0.0294 | 15859 | 0.666902 |
| nemotron | completo | `781e779ee4ca` | vllm 0.32.0 / bfloat16 | 216.10 | 14.06 | 0.0185 | 17683 | 0.518100 |
| harrier | completo | `848ea1b5d15e` | llama.cpp aa631e031e8043809cc9e79ad0a1488dcd80c4db HTTP embedding server / Q6_K | 162.60 | 120.85 | 0.0771 | 34067 | 0.706764 |

## Métricas

### nomic

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.7126 | 0.8490 | 1.0000 | 0.8650 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.3980 | 0.3980 | 0.8000 | 0.4681 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.3980 | 0.3980 | 0.7500 | 0.4600 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.697443.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 4 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:0645c9c8f5a1936dad4fbd2fb4326e1ca7a7925a6823fd8a23e046c8e8e5c58f` (2026-11-16; eitb/Desalojan la acampada por la vivienda de la plaza de Catalunya de Barcelona.md); coseno=0.651877.
  - #2 `sha256:5d662652fc5e1cf3a04b06e7e9646a5da17ff5f83aaa8c6028360e37e9f31585` (2026-11-16; 20minutos/El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya.md); coseno=0.698697.
  - #3 `sha256:af19ad14e61759cffd476c27e51f2747e175c0dee78202b75123fefea3d425e0` (2026-11-16; antena3/La Guardia Urbana desaloja por sorpresa la acampada por el derecho a la vivienda en Barcelona.md); coseno=0.652749.
  - #4 `sha256:90b52e7bf1970fda4e2f006dd3500ff1cf24348bcff86954a151011f1dc3cce2` (2026-11-16T08:08; diario_publico/Los Mossos d'Esquadra y la Guardia Urbana desalojan la acampada por la vivienda de Barcelona.md); coseno=0.669299.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 11 relevantes; Recall@5=0.0909; RR=0.5000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:fdcdb624487e8c53f69a425a68e5fb57c0aab4c5abbb1c250b8e4d7f18fd4683` (2026-10-31T20:16; g24/A acampada de Sol comeza a mudarse aos barrios para preparar a folga xeral.md); coseno=0.630123.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 18 relevantes; Recall@5=0.0556; RR=1.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `dialogo-vivienda-portugal-noviembre-2026` (calibration): ¿Con quién anunció el primer ministro de Portugal que se reuniría para buscar soluciones a la crisis de vivienda? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:0d7cdef97b5d0914877d272b4be397d60185a155f7d3f4fda583aebced538e3c` (2026-11-03T23:11; g24/O Goberno portugués inicia un diálogo cos partidos para buscar solucións á crise da vivenda.md); coseno=0.692614.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `subida-salarial-empleados-publicos-2027` (calibration): ¿Qué subida salarial aprobó la Diputación Permanente para los empleados públicos en 2027 y desde cuándo se aplicaría? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:738ddf938c0ce53caf9967e8ae230a873693d166e33e33dd2ecb46eff1203120` (2026-11-26T11:24; g24/O Congreso valida a subida salarial do 4,5 % aos empregados públicos para 2027.md); coseno=0.624476.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `nueva-ley-incendios-galicia-2026` (calibration): ¿Qué nueva facultad concede a los agentes el proyecto de ley gallego contra los incendios forestales? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:76f9face942d5ed10fe16dd8afdbb48fb5771c0e5eaab5a16a89d68c25bd0686` (2026-11-09T14:22; g24/A Xunta remite ao Parlamento a nova lei contra os incendios forestais.md); coseno=0.629606.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `incidencias-temporal-galicia-noviembre-2026` (evaluation): ¿Cuántas incidencias gestionó el 112 Galicia el martes 17 de noviembre y qué racha máxima de viento se registró? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:75f48bdfc03da186a040e0d2494f9ebf600d080a7eb6852b93815746d3ea6598` (2026-11-17T19:56; g24/Galicia suma 220 novas incidencias polo temporal, que deixou refachos de vento de case 150 km_h.md); coseno=0.634491.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `tormentas-guarda-rosal-noviembre-2026` (evaluation): ¿Cuántos rayos se registraron durante las tormentas de A Guarda y O Rosal y qué daños se notificaron en viviendas de O Rosal? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f6ba98a5920e16ccdbb25fc8d631fda8b069183443ae56e76638be51afe7404a` (2026-11-10T14:28; g24/As treboadas provocan danos en varias casas da Guarda e O Rosal.md); coseno=0.706882.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `inundacion-garaje-santiago-noviembre-2026` (evaluation): ¿Qué causó la inundación del garaje de Santiago de Compostela y cuántos coches resultaron afectados? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:fa932cd2989124e40783098a2425d284935fe9d3a2d5e9a23436d13a7fe4ee82` (2026-11-25T13:57; g24/A inundación dun garaxe dana 15 coches en Santiago de Compostela.md); coseno=0.719219.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `veredicto-dana-leonte-noviembre-2026` (evaluation): ¿Qué delitos consideró probados el jurado popular en el caso de Dana Leonte y qué medida se acordó tras el veredicto? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 4 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-vivienda-berriozar-noviembre-2026` (evaluation): ¿Qué edades tenían las dos mujeres trasladadas al hospital tras el incendio de una vivienda en Berriozar y qué lesiones presentaban? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f88251bdecbee4d613261f7d4398fb14abb48ee0573680995761c46e69a5a88e` (2026-11-23; eitb/Dos mujeres trasladadas al hospital tras un incendio en una vivienda en Berriozar.md); coseno=0.738943.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-formentor-noviembre-2026` (evaluation): ¿Cuántas hectáreas había calcinado el incendio de Formentor y qué dificultad afectaba a la coordinación de los equipos? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:c39c65ac4a34798fa32baec77efb889055baf56074204fc147cce35792114371` (2026-11-23; diario_publico/¿Qué sabemos del incendio de Formentor que sigue activo en Mallorca_.md); coseno=0.632100.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `investigacion-incendios-casas-don-pedro-2026` (evaluation): ¿Qué posible motivo atribuyó la Guardia Civil a los incendios investigados en Casas de Don Pedro? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:41e4617e87a200de8ddfebc686ca77a474001acd935faf5ad41f8d2bdf6898fd` (2026-11-16; 20minutos/Investigado un vecino de Casas de Don Pedro (Badajoz) acusado de provocar cinco incendios forestales por rencillas vecinales.md); coseno=0.650701.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 6 relevantes; Recall@5=0.1667; RR=1.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `ataque-ruso-kiev-noviembre-2026` (evaluation): ¿Qué daños humanos y materiales se atribuyeron al ataque ruso contra Kyiv del 20 de noviembre de 2026? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

### f2llm

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.6821 | 0.7260 | 1.0000 | 0.8028 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.4174 | 0.4174 | 0.8000 | 0.4852 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.4174 | 0.4174 | 0.8000 | 0.4852 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.775727.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:5d662652fc5e1cf3a04b06e7e9646a5da17ff5f83aaa8c6028360e37e9f31585` (2026-11-16; 20minutos/El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya.md); coseno=0.683315.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 11 relevantes; Recall@5=0.0909; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 18 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `dialogo-vivienda-portugal-noviembre-2026` (calibration): ¿Con quién anunció el primer ministro de Portugal que se reuniría para buscar soluciones a la crisis de vivienda? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:0d7cdef97b5d0914877d272b4be397d60185a155f7d3f4fda583aebced538e3c` (2026-11-03T23:11; g24/O Goberno portugués inicia un diálogo cos partidos para buscar solucións á crise da vivenda.md); coseno=0.714340.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `subida-salarial-empleados-publicos-2027` (calibration): ¿Qué subida salarial aprobó la Diputación Permanente para los empleados públicos en 2027 y desde cuándo se aplicaría? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:738ddf938c0ce53caf9967e8ae230a873693d166e33e33dd2ecb46eff1203120` (2026-11-26T11:24; g24/O Congreso valida a subida salarial do 4,5 % aos empregados públicos para 2027.md); coseno=0.666902.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `nueva-ley-incendios-galicia-2026` (calibration): ¿Qué nueva facultad concede a los agentes el proyecto de ley gallego contra los incendios forestales? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:76f9face942d5ed10fe16dd8afdbb48fb5771c0e5eaab5a16a89d68c25bd0686` (2026-11-09T14:22; g24/A Xunta remite ao Parlamento a nova lei contra os incendios forestais.md); coseno=0.679522.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `incidencias-temporal-galicia-noviembre-2026` (evaluation): ¿Cuántas incidencias gestionó el 112 Galicia el martes 17 de noviembre y qué racha máxima de viento se registró? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:75f48bdfc03da186a040e0d2494f9ebf600d080a7eb6852b93815746d3ea6598` (2026-11-17T19:56; g24/Galicia suma 220 novas incidencias polo temporal, que deixou refachos de vento de case 150 km_h.md); coseno=0.773171.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `tormentas-guarda-rosal-noviembre-2026` (evaluation): ¿Cuántos rayos se registraron durante las tormentas de A Guarda y O Rosal y qué daños se notificaron en viviendas de O Rosal? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f6ba98a5920e16ccdbb25fc8d631fda8b069183443ae56e76638be51afe7404a` (2026-11-10T14:28; g24/As treboadas provocan danos en varias casas da Guarda e O Rosal.md); coseno=0.759993.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `inundacion-garaje-santiago-noviembre-2026` (evaluation): ¿Qué causó la inundación del garaje de Santiago de Compostela y cuántos coches resultaron afectados? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:fa932cd2989124e40783098a2425d284935fe9d3a2d5e9a23436d13a7fe4ee82` (2026-11-25T13:57; g24/A inundación dun garaxe dana 15 coches en Santiago de Compostela.md); coseno=0.776799.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `veredicto-dana-leonte-noviembre-2026` (evaluation): ¿Qué delitos consideró probados el jurado popular en el caso de Dana Leonte y qué medida se acordó tras el veredicto? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:43a52901ca5ac69aa19f89fef8786f21dd8f8dad0da371c8ad327c686437a254` (2026-11-13; 20minutos/Declaran culpable de asesinato al novio de Dana Leonte y acuerdan su ingreso en prisión.md); coseno=0.709420.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 4 relevantes; Recall@5=0.2500; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-vivienda-berriozar-noviembre-2026` (evaluation): ¿Qué edades tenían las dos mujeres trasladadas al hospital tras el incendio de una vivienda en Berriozar y qué lesiones presentaban? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f88251bdecbee4d613261f7d4398fb14abb48ee0573680995761c46e69a5a88e` (2026-11-23; eitb/Dos mujeres trasladadas al hospital tras un incendio en una vivienda en Berriozar.md); coseno=0.779478.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-formentor-noviembre-2026` (evaluation): ¿Cuántas hectáreas había calcinado el incendio de Formentor y qué dificultad afectaba a la coordinación de los equipos? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:c39c65ac4a34798fa32baec77efb889055baf56074204fc147cce35792114371` (2026-11-23; diario_publico/¿Qué sabemos del incendio de Formentor que sigue activo en Mallorca_.md); coseno=0.724180.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `investigacion-incendios-casas-don-pedro-2026` (evaluation): ¿Qué posible motivo atribuyó la Guardia Civil a los incendios investigados en Casas de Don Pedro? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:41e4617e87a200de8ddfebc686ca77a474001acd935faf5ad41f8d2bdf6898fd` (2026-11-16; 20minutos/Investigado un vecino de Casas de Don Pedro (Badajoz) acusado de provocar cinco incendios forestales por rencillas vecinales.md); coseno=0.671341.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 6 relevantes; Recall@5=0.1667; RR=1.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `ataque-ruso-kiev-noviembre-2026` (evaluation): ¿Qué daños humanos y materiales se atribuyeron al ataque ruso contra Kyiv del 20 de noviembre de 2026? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

### nemotron

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.7460 | 0.8323 | 1.0000 | 0.8764 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.4341 | 0.4341 | 0.9000 | 0.5321 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.4341 | 0.4341 | 0.8500 | 0.5239 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.779750.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 4 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:0645c9c8f5a1936dad4fbd2fb4326e1ca7a7925a6823fd8a23e046c8e8e5c58f` (2026-11-16; eitb/Desalojan la acampada por la vivienda de la plaza de Catalunya de Barcelona.md); coseno=0.564159.
  - #2 `sha256:5d662652fc5e1cf3a04b06e7e9646a5da17ff5f83aaa8c6028360e37e9f31585` (2026-11-16; 20minutos/El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya.md); coseno=0.628795.
  - #3 `sha256:af19ad14e61759cffd476c27e51f2747e175c0dee78202b75123fefea3d425e0` (2026-11-16; antena3/La Guardia Urbana desaloja por sorpresa la acampada por el derecho a la vivienda en Barcelona.md); coseno=0.555236.
  - #4 `sha256:90b52e7bf1970fda4e2f006dd3500ff1cf24348bcff86954a151011f1dc3cce2` (2026-11-16T08:08; diario_publico/Los Mossos d'Esquadra y la Guardia Urbana desalojan la acampada por la vivienda de Barcelona.md); coseno=0.561306.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 11 relevantes; Recall@5=0.0909; RR=0.5000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 3 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:aaeacc83e116bddd3293ade079a161a5f6ef37394e1e32e0e0afcd4a232c215d` (2026-11-02; antena3/Los acampados en Sol reavivan la protesta tras comenzar a desmontar sus tiendas.md); coseno=0.552652.
  - #2 `sha256:fdcdb624487e8c53f69a425a68e5fb57c0aab4c5abbb1c250b8e4d7f18fd4683` (2026-10-31T20:16; g24/A acampada de Sol comeza a mudarse aos barrios para preparar a folga xeral.md); coseno=0.554655.
  - #3 `sha256:b27d7d48248451c4198c51fe645b9b2f7c86492c98eea3a6584810d1756279dd` (2026-10-31; eitb/La mayoría de los acampados de Sol comienza a abandonar la plaza para trasladar el movimiento _a los barrios_.md); coseno=0.557490.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 18 relevantes; Recall@5=0.1667; RR=1.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `dialogo-vivienda-portugal-noviembre-2026` (calibration): ¿Con quién anunció el primer ministro de Portugal que se reuniría para buscar soluciones a la crisis de vivienda? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:0d7cdef97b5d0914877d272b4be397d60185a155f7d3f4fda583aebced538e3c` (2026-11-03T23:11; g24/O Goberno portugués inicia un diálogo cos partidos para buscar solucións á crise da vivenda.md); coseno=0.620641.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `subida-salarial-empleados-publicos-2027` (calibration): ¿Qué subida salarial aprobó la Diputación Permanente para los empleados públicos en 2027 y desde cuándo se aplicaría? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:738ddf938c0ce53caf9967e8ae230a873693d166e33e33dd2ecb46eff1203120` (2026-11-26T11:24; g24/O Congreso valida a subida salarial do 4,5 % aos empregados públicos para 2027.md); coseno=0.518100.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `nueva-ley-incendios-galicia-2026` (calibration): ¿Qué nueva facultad concede a los agentes el proyecto de ley gallego contra los incendios forestales? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:76f9face942d5ed10fe16dd8afdbb48fb5771c0e5eaab5a16a89d68c25bd0686` (2026-11-09T14:22; g24/A Xunta remite ao Parlamento a nova lei contra os incendios forestais.md); coseno=0.578887.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `incidencias-temporal-galicia-noviembre-2026` (evaluation): ¿Cuántas incidencias gestionó el 112 Galicia el martes 17 de noviembre y qué racha máxima de viento se registró? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:75f48bdfc03da186a040e0d2494f9ebf600d080a7eb6852b93815746d3ea6598` (2026-11-17T19:56; g24/Galicia suma 220 novas incidencias polo temporal, que deixou refachos de vento de case 150 km_h.md); coseno=0.610433.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `tormentas-guarda-rosal-noviembre-2026` (evaluation): ¿Cuántos rayos se registraron durante las tormentas de A Guarda y O Rosal y qué daños se notificaron en viviendas de O Rosal? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f6ba98a5920e16ccdbb25fc8d631fda8b069183443ae56e76638be51afe7404a` (2026-11-10T14:28; g24/As treboadas provocan danos en varias casas da Guarda e O Rosal.md); coseno=0.661028.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `inundacion-garaje-santiago-noviembre-2026` (evaluation): ¿Qué causó la inundación del garaje de Santiago de Compostela y cuántos coches resultaron afectados? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:fa932cd2989124e40783098a2425d284935fe9d3a2d5e9a23436d13a7fe4ee82` (2026-11-25T13:57; g24/A inundación dun garaxe dana 15 coches en Santiago de Compostela.md); coseno=0.748130.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `veredicto-dana-leonte-noviembre-2026` (evaluation): ¿Qué delitos consideró probados el jurado popular en el caso de Dana Leonte y qué medida se acordó tras el veredicto? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:43a52901ca5ac69aa19f89fef8786f21dd8f8dad0da371c8ad327c686437a254` (2026-11-13; 20minutos/Declaran culpable de asesinato al novio de Dana Leonte y acuerdan su ingreso en prisión.md); coseno=0.577253.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 4 relevantes; Recall@5=0.2500; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-vivienda-berriozar-noviembre-2026` (evaluation): ¿Qué edades tenían las dos mujeres trasladadas al hospital tras el incendio de una vivienda en Berriozar y qué lesiones presentaban? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f88251bdecbee4d613261f7d4398fb14abb48ee0573680995761c46e69a5a88e` (2026-11-23; eitb/Dos mujeres trasladadas al hospital tras un incendio en una vivienda en Berriozar.md); coseno=0.780184.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-formentor-noviembre-2026` (evaluation): ¿Cuántas hectáreas había calcinado el incendio de Formentor y qué dificultad afectaba a la coordinación de los equipos? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:c39c65ac4a34798fa32baec77efb889055baf56074204fc147cce35792114371` (2026-11-23; diario_publico/¿Qué sabemos del incendio de Formentor que sigue activo en Mallorca_.md); coseno=0.589064.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `investigacion-incendios-casas-don-pedro-2026` (evaluation): ¿Qué posible motivo atribuyó la Guardia Civil a los incendios investigados en Casas de Don Pedro? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:41e4617e87a200de8ddfebc686ca77a474001acd935faf5ad41f8d2bdf6898fd` (2026-11-16; 20minutos/Investigado un vecino de Casas de Don Pedro (Badajoz) acusado de provocar cinco incendios forestales por rencillas vecinales.md); coseno=0.608264.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 6 relevantes; Recall@5=0.1667; RR=1.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `ataque-ruso-kiev-noviembre-2026` (evaluation): ¿Qué daños humanos y materiales se atribuyeron al ataque ruso contra Kyiv del 20 de noviembre de 2026? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

### harrier

**Similitud sin aplicar umbral** (`similarity_ranked_all`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.7543 | 0.8323 | 1.0000 | 0.8754 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Candidatos admitidos antes de reordenar** (`before_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.4174 | 0.4174 | 0.8000 | 0.4852 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

**Después de reordenar** (`after_reranking`)

| Revisión | Cobertura | Consultas evaluables | Recall@5 | Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| human_reviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |
| ai_reviewed | 1.000 | 10 | 0.4174 | 0.4174 | 0.7500 | 0.4770 |
| unreviewed | 0.000 | 0 | n/d | n/d | n/d | n/d |

#### Resultados por consulta

- `perfil-votante-vox-cis-29n` (calibration): Según el último estudio preelectoral del CIS para el 29N, ¿qué rasgos caracterizan al votante de Vox? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:a2b7f3d0f4d71998fca0fd794ab40f9c3aae46f85ab95010317db6c3385357ef` (2026-11-25; 20minutos/Así es el perfil del votante de Vox en las elecciones generales del 29N, según el CIS.md); coseno=0.737279.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `desalojo-acampada-plaza-catalunya` (evaluation): ¿Cuántas personas y tiendas fueron desalojadas de la acampada por la vivienda en la plaza de Catalunya y qué uso se preveía para la plaza? 4 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:0645c9c8f5a1936dad4fbd2fb4326e1ca7a7925a6823fd8a23e046c8e8e5c58f` (2026-11-16; eitb/Desalojan la acampada por la vivienda de la plaza de Catalunya de Barcelona.md); coseno=0.723196.
  - #2 `sha256:5d662652fc5e1cf3a04b06e7e9646a5da17ff5f83aaa8c6028360e37e9f31585` (2026-11-16; 20minutos/El desalojo de la acampada abre la puerta a la Navidad de plaza Catalunya.md); coseno=0.733600.
  - #3 `sha256:af19ad14e61759cffd476c27e51f2747e175c0dee78202b75123fefea3d425e0` (2026-11-16; antena3/La Guardia Urbana desaloja por sorpresa la acampada por el derecho a la vivienda en Barcelona.md); coseno=0.716778.
  - #4 `sha256:90b52e7bf1970fda4e2f006dd3500ff1cf24348bcff86954a151011f1dc3cce2` (2026-11-16T08:08; diario_publico/Los Mossos d'Esquadra y la Guardia Urbana desalojan la acampada por la vivienda de Barcelona.md); coseno=0.723207.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 11 relevantes; Recall@5=0.0909; RR=0.5000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `final-copa-del-rey-2026` (calibration): ¿Qué equipo ganó la final de la Copa del Rey de fútbol de 2026 y cuál fue el resultado? 0 candidatos; abstención=True; sin respuesta según revisión automática=True.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `acampada-26s-barrios-es-gl` (evaluation): ¿Para qué anunció la Acampada 26-S que trasladaría su actividad a los barrios? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 18 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `dialogo-vivienda-portugal-noviembre-2026` (calibration): ¿Con quién anunció el primer ministro de Portugal que se reuniría para buscar soluciones a la crisis de vivienda? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:0d7cdef97b5d0914877d272b4be397d60185a155f7d3f4fda583aebced538e3c` (2026-11-03T23:11; g24/O Goberno portugués inicia un diálogo cos partidos para buscar solucións á crise da vivenda.md); coseno=0.742637.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `subida-salarial-empleados-publicos-2027` (calibration): ¿Qué subida salarial aprobó la Diputación Permanente para los empleados públicos en 2027 y desde cuándo se aplicaría? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:738ddf938c0ce53caf9967e8ae230a873693d166e33e33dd2ecb46eff1203120` (2026-11-26T11:24; g24/O Congreso valida a subida salarial do 4,5 % aos empregados públicos para 2027.md); coseno=0.745634.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `nueva-ley-incendios-galicia-2026` (calibration): ¿Qué nueva facultad concede a los agentes el proyecto de ley gallego contra los incendios forestales? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:76f9face942d5ed10fe16dd8afdbb48fb5771c0e5eaab5a16a89d68c25bd0686` (2026-11-09T14:22; g24/A Xunta remite ao Parlamento a nova lei contra os incendios forestais.md); coseno=0.706764.
  - Métricas comparativas excluidas: esta consulta pertenece a calibración del umbral.
- `incidencias-temporal-galicia-noviembre-2026` (evaluation): ¿Cuántas incidencias gestionó el 112 Galicia el martes 17 de noviembre y qué racha máxima de viento se registró? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:75f48bdfc03da186a040e0d2494f9ebf600d080a7eb6852b93815746d3ea6598` (2026-11-17T19:56; g24/Galicia suma 220 novas incidencias polo temporal, que deixou refachos de vento de case 150 km_h.md); coseno=0.720768.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `tormentas-guarda-rosal-noviembre-2026` (evaluation): ¿Cuántos rayos se registraron durante las tormentas de A Guarda y O Rosal y qué daños se notificaron en viviendas de O Rosal? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f6ba98a5920e16ccdbb25fc8d631fda8b069183443ae56e76638be51afe7404a` (2026-11-10T14:28; g24/As treboadas provocan danos en varias casas da Guarda e O Rosal.md); coseno=0.764861.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `inundacion-garaje-santiago-noviembre-2026` (evaluation): ¿Qué causó la inundación del garaje de Santiago de Compostela y cuántos coches resultaron afectados? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:fa932cd2989124e40783098a2425d284935fe9d3a2d5e9a23436d13a7fe4ee82` (2026-11-25T13:57; g24/A inundación dun garaxe dana 15 coches en Santiago de Compostela.md); coseno=0.770226.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `veredicto-dana-leonte-noviembre-2026` (evaluation): ¿Qué delitos consideró probados el jurado popular en el caso de Dana Leonte y qué medida se acordó tras el veredicto? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:43a52901ca5ac69aa19f89fef8786f21dd8f8dad0da371c8ad327c686437a254` (2026-11-13; 20minutos/Declaran culpable de asesinato al novio de Dana Leonte y acuerdan su ingreso en prisión.md); coseno=0.732462.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 4 relevantes; Recall@5=0.2500; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-vivienda-berriozar-noviembre-2026` (evaluation): ¿Qué edades tenían las dos mujeres trasladadas al hospital tras el incendio de una vivienda en Berriozar y qué lesiones presentaban? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:f88251bdecbee4d613261f7d4398fb14abb48ee0573680995761c46e69a5a88e` (2026-11-23; eitb/Dos mujeres trasladadas al hospital tras un incendio en una vivienda en Berriozar.md); coseno=0.801998.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=1.0000; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `incendio-formentor-noviembre-2026` (evaluation): ¿Cuántas hectáreas había calcinado el incendio de Formentor y qué dificultad afectaba a la coordinación de los equipos? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:c39c65ac4a34798fa32baec77efb889055baf56074204fc147cce35792114371` (2026-11-23; diario_publico/¿Qué sabemos del incendio de Formentor que sigue activo en Mallorca_.md); coseno=0.712026.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 3 relevantes; Recall@5=0.3333; RR=1.0000; artículo más reciente recuperado=True.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `investigacion-incendios-casas-don-pedro-2026` (evaluation): ¿Qué posible motivo atribuyó la Guardia Civil a los incendios investigados en Casas de Don Pedro? 1 candidatos; abstención=False; sin respuesta según revisión automática=False.
  - #1 `sha256:41e4617e87a200de8ddfebc686ca77a474001acd935faf5ad41f8d2bdf6898fd` (2026-11-16; 20minutos/Investigado un vecino de Casas de Don Pedro (Badajoz) acusado de provocar cinco incendios forestales por rencillas vecinales.md); coseno=0.768577.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 6 relevantes; Recall@5=0.1667; RR=1.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
- `ataque-ruso-kiev-noviembre-2026` (evaluation): ¿Qué daños humanos y materiales se atribuyeron al ataque ruso contra Kyiv del 20 de noviembre de 2026? 0 candidatos; abstención=True; sin respuesta según revisión automática=False.
  - human_reviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.
  - ai_reviewed: 103 parejas; 1 relevantes; Recall@5=0.0000; RR=0.0000; artículo más reciente recuperado=False.
  - unreviewed: 0 parejas; 0 relevantes; Recall@5=n/d; RR=n/d; artículo más reciente recuperado=False.

Las listas completas con puntuaciones y los detalles de cobertura se conservan en `run.json`.

## Limitaciones

- El conjunto es pequeño y usa exclusivamente juicios automáticos; no constituye una referencia gold humana.
- La calibración optimiza F1 micro sobre los pares revisados de acontecimientos de calibración; su tamaño limita la generalización.
- La diversidad lexical es un proxy textual, no una evaluación de enfoques editoriales.
- La memoria GPU es un máximo muestreado cada 0,5 segundos; no equivale a una medida de pico exacta.
- Los vectores se agregan por artículo mediante el máximo coseno de sus fragmentos.

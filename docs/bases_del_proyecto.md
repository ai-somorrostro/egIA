# Bases del proyecto

Descripción funcional del sistema **egIA** (fact-checking asistido por IA):
ingesta de noticias, resolución de consultas y generación del informe diario.

> **Documento histórico de requisitos**, no una descripción verificada del
> comportamiento actual. La implementación actual usa ingesta programada o
> manual, separada de las consultas: no lanza el scraper desde una pregunta
> sin resultados. Devuelve un mensaje cuando no encuentra noticias, pero este
> documento no acredita que exista un aviso automático a desarrolladores ni
> la sección de redes sociales descrita abajo. El endpoint de noticias diarias
> consulta PostgreSQL. Para el flujo vigente, consulta el
> [README](../README.md) y la [guía de la API](api.md).

## 1. Ingesta de noticias (scraper)

El scraper se ejecuta **2 veces al día** y recoge **todas las noticias de todos
los periódicos disponibles**.

| Ejecución | Hora  |
| --------- | ----- |
| Mañana    | 10:00 |
| Tarde     | 17:00 |

## 2. Flujo de resolución de una consulta

1. El agente recibe la pregunta del usuario y **revisa primero la base de datos
   local**.
2. Si **no** encuentra la noticia, responde al usuario con el mensaje
   *"Buscando en internet"* y **llama al scraper**.
3. Espera a que el scraper descargue y, a continuación, **vuelve a revisar la
   base de datos**.
4. Cuando la noticia ya está en la base de datos, **llama a la API de
   Fact Checking** y guarda la información del fact check de esa noticia.

```mermaid
sequenceDiagram
    participant U as Usuario
    participant A as Agente
    participant DB as Base de datos local
    participant S as Scraper
    participant F as API Fact Checking

    U->>A: Pregunta
    A->>DB: Buscar noticia
    alt Noticia encontrada
        DB-->>A: Resultado
    else No encontrada
        A->>U: "Buscando en internet"
        A->>S: Ejecutar descarga
        S->>DB: Insertar noticias
        A->>DB: Volver a buscar
        DB-->>A: Resultado
    end
    A->>F: Consultar fact check
    F-->>A: Información del fact check
    A->>DB: Guardar fact check
    A-->>U: Respuesta
```

## 3. Caso sin resultados

Si tras la búsqueda **no se encuentra nada relacionado**:

- El agente responde al usuario:
  *"No he encontrado ninguna noticia relacionada, podrías indicarme la fuente"*.
- Además, **genera un aviso a los desarrolladores**.

## 4. Informe diario

Se genera un **informe diario** que incluye:

- Las **noticias del día**.
- Una sección **"burrada del día"**, construida con información extraída de
  **redes sociales de cuentas relevantes** (Vito Quiles u otras).

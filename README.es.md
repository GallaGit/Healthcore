# HealthCore

Plataforma interna de operaciones para una red de 12 clínicas ambulatorias en Estados Unidos y el Reino Unido.

HealthCore ofrece al personal un asistente de conocimiento sobre las políticas de la empresa, un gestor de incidentes con análisis de CSV, consultas de inventario en vivo y un pipeline de admisión de RFP con aprobación humana. Un servidor MCP propio expone esas herramientas operativas al agente, y los guardrails rechazan PHI de pacientes antes de que se ejecute cualquier herramienta. El monorepo también incluye el sitio web público de HealthCore.

_These instructions are also available in [English](./README.md)._

## Captura

![Login del backoffice de HealthCore con su auditoría Lighthouse de escritorio: 98 en accesibilidad, 100 en buenas prácticas y 100 en SEO](./docs/audit/before/Backoffice-Desktop-test.png)

_Login del backoffice (`uis/backoffice`) y su auditoría Lighthouse de escritorio. Hay más capturas de auditoría en [`docs/audit/`](./docs/audit/)._

## Puntos destacados

- **Servidor MCP con OAuth 2.1.** Un servidor Model Context Protocol independiente (`mcps/incidents-inventory-mcp`, puerto 8100) expone consultas y altas de incidentes, el último ticket de RFP y el stock de inventario en solo lectura. Es un servidor de recursos OAuth 2.1: la API emite tokens de servicio RS256; las escrituras de inventario se rechazan siempre.
- **Agente LangGraph con guardrails de PHI.** Un agente de soporte recupera fragmentos de políticas desde Qdrant (RAG, umbral de recuperación 0.25), mantiene el estado de la conversación con un checkpointer MemorySaver y una memoria episódica aparte, y llama a las herramientas solo a través de MCP. Se bloquean prompts de jailbreak y de PHI de pacientes antes de ejecutar cualquier herramienta; las respuestas del modelo y las propuestas de memoria se revisan por contenido que parezca PHI. El personal chatea con él en el backoffice por WebSocket (`/agent/chat/ws`).
- **Admisión de RFP con aprobación humana.** El personal sube un PDF de solicitud. El pipeline clasifica la petición, bloquea PHI, redacta una respuesta y se detiene para la aprobación de departamento (checkpoints LangGraph con SqliteSaver). El estado se envía a la interfaz por SSE (`GET /rfp/events/stream`). Hay PDF de ejemplo en [`docs/rfp-request/rfp-requests/healthcore/`](./docs/rfp-request/rfp-requests/healthcore/).
- **Pipelines asíncronos.** Un flow de Prefect construye el rendimiento mensual de suministros por clínica y se encola con Celery (broker Redis; Flower se publica en el stack de desarrollo). Un modelo de previsión de ventas se puede entrenar y evaluar con los scripts de `scripts/`.
- **Backoffice para el personal y sitio público.** Aplicaciones Next.js 16 + React 19: el backoffice (`uis/backoffice`, puerto 3001) cubre incidentes, inventario, proveedores, chat de conocimiento, admisión de RFP, reporting, telemetría y cuentas; el sitio (`uis/website`, puerto 3000) es la landing pública y el formulario de solicitud.
- **Stacks de producción y desarrollo.** Docker Compose levanta juntos la API, el servidor MCP, las UIs, el worker, Redis y Qdrant (`docker-compose.yml` para un build estilo producción, `docker-compose.dev.yml` para recarga en caliente).

## Funcionalidades

- **Incidentes.** El personal autenticado puede registrar y seguir incidentes, ver un resumen y subir un CSV para analizarlo (`/incidents` en el backoffice; `POST /api/incidents/analyze`).
- **Inventario y proveedores.** El backoffice gestiona suministros médicos, entregas y consumos, además de un directorio de proveedores. El stock se calcula en Supabase Postgres; no se guarda como un acumulado.
- **Autenticación y cuentas.** Login JWT para el backoffice, perfiles y recuperación de contraseña por email con Resend. El registro público se puede cerrar con `ALLOW_PUBLIC_REGISTRATION`.
- **Telemetría.** La API recibe eventos en `POST /telemetry/events` y ofrece un informe operativo. El sitio web público no requiere autenticación (`/` y `/application`).

## Arquitectura

```mermaid
flowchart LR
  website["Sitio público :3000"]
  backoffice["Backoffice :3001"]
  api["API FastAPI :8000"]
  mcp["Servidor MCP :8100"]
  worker["Worker Celery"]
  redis["Redis"]
  qdrant["Qdrant"]
  db["Supabase Postgres"]
  llm["LLM Groq"]
  emb["Embeddings OpenRouter"]

  website --> api
  backoffice -->|"HTTP, WebSocket, SSE"| api
  api --> qdrant
  api --> db
  api --> redis
  api --> llm
  api --> emb
  api --> mcp
  mcp --> api
  worker --> redis
  worker --> db
```

El agente LangGraph de soporte corre dentro del proceso de la API. Recupera fragmentos de políticas desde Qdrant y llama a las herramientas operativas solo a través del servidor MCP. Usuarios, perfiles, el gestor de incidentes y el directorio de proveedores se guardan en TinyDB bajo `data/process/`. El inventario, el reporting y los datos transaccionales relacionados viven en Supabase Postgres. Redis es el broker de Celery, el backend de la memoria del agente en Docker y el canal pub/sub de los eventos SSE de RFP.

## Stack tecnológico

| Capa | Tecnología |
| --- | --- |
| Sitio público y backoffice | Next.js 16, React 19, TypeScript, Tailwind CSS 4 |
| API | FastAPI (Python 3.12), Uvicorn, SQLModel, TinyDB |
| Agente y RAG | LangGraph, Qdrant, Groq (API compatible con OpenAI), embeddings de OpenRouter, `langchain-mcp-adapters` |
| Servidor MCP | FastMCP + MCP Auth (`mcpauth`), HTTP Streamable protegido con OAuth en el puerto 8100 |
| Tareas | Celery, Redis, Flower, Prefect |
| Correo | Resend (recuperación de contraseña) |
| Orquestación local | Docker Compose (`docker-compose.yml`, `docker-compose.dev.yml`) |

## Estructura del repositorio

```text
uis/website/                   Sitio Next.js público (:3000)
uis/backoffice/                UI de operaciones para el personal (:3001)
services/app/                  Aplicación FastAPI
services/incidents_analysis/   Lógica compartida de análisis CSV
services/reporting/            API de reporting mensual
mcps/incidents-inventory-mcp/  Servidor MCP protegido con OAuth
data/pipelines/                Agente LangGraph, consulta RAG, flow Prefect, admisión de RFP
data/process/                  Indexación RAG y datos de ejecución
data/raw/                      Datasets de origen
data/eval/                     Conjuntos de evaluación
packages/shared/               Validación Python compartida (`healthcore_shared`)
src/                           Utilidades TypeScript compartidas que usa el backoffice
scripts/                       Seeds, runners de RFP, entrenamiento del modelo de ventas
docs/                          Documentación de diseño y el corpus de la base de conocimiento
tests/                         Tests de API, pipelines, MCP y seguridad
```

Briefing de la empresa: [`CONTEXT.md`](./CONTEXT.md).

## Cómo empezar

### Requisitos

- Docker y Docker Compose
- [uv](https://docs.astral.sh/uv/) y Python 3.12 (para tests y para ejecutar servicios en el host)
- Node.js 20 (solo si ejecutas las apps Next.js fuera de Compose)

### Entorno

Copia el archivo de ejemplo y rellena tus propios valores. No subas `.env` ni claves reales.

```bash
cp .env.example .env
```

Necesitarás una clave de Groq (`LLM_API_KEY`), una de OpenRouter (`EMBEDDING_API_KEY`) si usas el asistente de conocimiento, las variables de conexión de Supabase para inventario y reporting, y una clave de Resend si quieres el correo de recuperación de contraseña. Los valores por defecto orientados a Compose (URLs de Redis, Qdrant, API y MCP) ya están en [`.env.example`](./.env.example).

Genera valores aleatorios fuertes para `SECRET_KEY` y para los secretos de los clientes de servicio (`AGENT_TOOL_CLIENT_SECRET`, `MCP_BACKEND_CLIENT_SECRET`) antes de arrancar el agente o el servidor MCP. Con `SERVICE_CLIENTS_FROM_ENV=true` (el valor por defecto en Compose), la API registra esos clientes al arrancar.

### Arrancar el stack con Docker

Build estilo producción (sitio en el puerto 3000, backoffice en 3001, API en 8000, MCP en 8100):

```bash
docker compose up --build
# o: npm run docker:up
```

Overlay de desarrollo con recarga en caliente (también publica Flower en `http://localhost:5555`):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
# o: npm run docker:dev
```

Comprueba que la API y el servidor MCP están arriba:

```bash
curl http://localhost:8000/health
curl http://localhost:8100/health
```

Después abre [http://localhost:3000](http://localhost:3000) (sitio) y [http://localhost:3001](http://localhost:3001) (backoffice).

Redis y Qdrant se quedan en la red de Compose y no se publican en el host. Con el stack en marcha, indexa los documentos de la base de conocimiento en Qdrant (hace falta una credencial de embeddings válida):

```bash
uv run python -m data.process.rag
```

Seeds opcionales (desde la raíz del repo):

```bash
uv run python -m services.app.core.seed
uv run python -m services.app.core.inventory_seed
PYTHONPATH=packages/shared uv run python scripts/seed_incidents.py
```

### Desarrollo local sin Compose

La API, el servidor MCP y las UIs también pueden correr en el host. Redis, Qdrant y el worker siguen haciendo falta para el agente, la memoria, el SSE de RFP y el reporting.

```bash
# API
PYTHONPATH=packages/shared uv run python -m uvicorn services.app.main:app --reload

# Servidor MCP (la API ya debe estar en :8000)
PYTHONPATH=. uv run uvicorn incidents_inventory_mcp.app:app \
    --app-dir mcps/incidents-inventory-mcp --port 8100

# Sitio público
cd uis/website && npm install && npm run dev

# Backoffice (puerto 3001, para no chocar con el sitio)
cd uis/backoffice && npm install && PORT=3001 npm run dev
```

## Tests

```bash
uv sync --group dev
uv run python -m pytest
```

Suites concretas:

```bash
uv run python -m pytest tests/mcps -q
uv run python -m pytest tests/pipelines -q
```

Tests unitarios de autenticación del backoffice:

```bash
cd uis/backoffice && npm run test:auth
```

## Documentación

| Tema | Documento |
| --- | --- |
| Briefing de la empresa | [`CONTEXT.md`](./CONTEXT.md) |
| Propuesta de arquitectura | [`docs/architecture/ARCHITECTURE_PROPOSAL.es.md`](./docs/architecture/ARCHITECTURE_PROPOSAL.es.md) |
| Diseño RAG | [`docs/rag/rag-design.md`](./docs/rag/rag-design.md) |
| Grafo del agente y transporte MCP | [`docs/rag/agent-graph.md`](./docs/rag/agent-graph.md) |
| Servidor MCP | [`docs/mcp/mcp-server.md`](./docs/mcp/mcp-server.md), [`mcps/incidents-inventory-mcp/README.es.md`](./mcps/incidents-inventory-mcp/README.es.md) |
| Corpus de la base de conocimiento | [`docs/company-knowledge-base/README.md`](./docs/company-knowledge-base/README.md) |
| Briefing de RFP y PDF de ejemplo | [`docs/rfp-request/healthcore-BRIEFING.es.md`](./docs/rfp-request/healthcore-BRIEFING.es.md) |
| Gestor de incidentes | [`docs/incident-manager/CONTEXT-HealthCore.es.md`](./docs/incident-manager/CONTEXT-HealthCore.es.md) |
| Inventario | [`docs/inventory/CONTEXT-HealthCore.es.md`](./docs/inventory/CONTEXT-HealthCore.es.md) |
| Directorio de proveedores | [`docs/supplier-directory/CONTEXT-HealthCore.es.md`](./docs/supplier-directory/CONTEXT-HealthCore.es.md) |
| Pipelines de datos | [`data/pipelines/PIPELINE_DESIGN.es.md`](./data/pipelines/PIPELINE_DESIGN.es.md) |
| Previsión de ventas | [`docs/sales-forecasting/CONTEXT-healthcore.es.md`](./docs/sales-forecasting/CONTEXT-healthcore.es.md) |
| Chat por WebSocket | [`docs/real-time-comunication/websocket-part2-design.md`](./docs/real-time-comunication/websocket-part2-design.md) |
| SSE de RFP | [`docs/real-time-notification/sse-part1-design.md`](./docs/real-time-notification/sse-part1-design.md) |
| Plan de telemetría | [`docs/telemetry/telemetry-plan.es.md`](./docs/telemetry/telemetry-plan.es.md) |
| Notas de API y UI | [`services/README.es.md`](./services/README.es.md), [`uis/README.es.md`](./uis/README.es.md) |
| Índice de docs | [`docs/README.es.md`](./docs/README.es.md) |

## Autor

[Ociel Gallardo](https://github.com/GallaGit)

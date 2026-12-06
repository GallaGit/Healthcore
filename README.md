# HealthCore

Internal operations platform for a 12-clinic outpatient network in the United States and the United Kingdom.

HealthCore gives clinic staff a knowledge assistant over company policies, an incident manager with CSV analysis, live inventory answers, and an RFP intake pipeline with human-in-the-loop approval. A dedicated MCP server exposes those operational tools to the agent, and guardrails refuse patient PHI before any tool runs. The monorepo also includes the public HealthCore website.

_Esta documentación también está en [español](./README.es.md)._

## Screenshot

![HealthCore backoffice sign-in with its Lighthouse desktop audit: 98 accessibility, 100 best practices, 100 SEO](./docs/audit/before/Backoffice-Desktop-test.png)

_Backoffice sign-in (`uis/backoffice`) and its Lighthouse desktop audit. More audit captures live in [`docs/audit/`](./docs/audit/)._

## Highlights

- **OAuth 2.1 MCP server.** A standalone Model Context Protocol server (`mcps/incidents-inventory-mcp`, port 8100) exposes incident lookups and writes, the latest RFP ticket, and read-only inventory stock. It is an OAuth 2.1 resource server: the API issues RS256 service tokens; inventory writes are always refused.
- **LangGraph agent with PHI guardrails.** A support agent retrieves policy chunks from Qdrant (RAG, retrieval threshold 0.25), keeps conversation state with a MemorySaver checkpointer and a separate episodic memory store, and talks to tools only through MCP. Jailbreak and patient-PHI prompts are blocked before any tool runs; model outputs and memory proposals are screened for PHI-like content. Staff chat with it in the backoffice over a WebSocket (`/agent/chat/ws`).
- **RFP intake with human approval.** Staff upload a request PDF. The pipeline classifies the request, blocks PHI, drafts a response, and pauses for department approval (LangGraph SqliteSaver checkpoints). Status updates stream to the UI over SSE (`GET /rfp/events/stream`). Sample PDFs live in [`docs/rfp-request/rfp-requests/healthcore/`](./docs/rfp-request/rfp-requests/healthcore/).
- **Async pipelines.** A Prefect flow builds monthly clinic supply performance and is queued through Celery (Redis broker; Flower is published in the dev stack). A sales-forecasting model can be trained and evaluated from scripts under `scripts/`.
- **Staff backoffice and public site.** Next.js 16 + React 19 apps: the backoffice (`uis/backoffice`, port 3001) covers incidents, inventory, suppliers, knowledge chat, RFP intake, reporting, telemetry, and accounts; the website (`uis/website`, port 3000) is the public landing and application form.
- **Production and dev stacks.** Docker Compose runs the API, MCP server, UIs, worker, Redis, and Qdrant together (`docker-compose.yml` for a production-like build, `docker-compose.dev.yml` for hot reload).

## Features

- **Incidents.** Authenticated staff can register and track incidents, inspect a summary, and upload a CSV for analysis (`/incidents` in the backoffice; `POST /api/incidents/analyze`).
- **Inventory and suppliers.** The backoffice manages medical supplies, deliveries, and usage, plus a supplier directory. Stock levels are computed in Supabase Postgres, not stored as a running total.
- **Auth and accounts.** JWT login for the backoffice, profiles, and password-reset email via Resend. Public registration can be disabled with `ALLOW_PUBLIC_REGISTRATION`.
- **Telemetry.** The API accepts events at `POST /telemetry/events` and exposes an operational report. The public website remains unauthenticated (`/` and `/application`).

## Architecture

```mermaid
flowchart LR
  website["Public website :3000"]
  backoffice["Backoffice :3001"]
  api["FastAPI API :8000"]
  mcp["MCP server :8100"]
  worker["Celery worker"]
  redis["Redis"]
  qdrant["Qdrant"]
  db["Supabase Postgres"]
  llm["Groq LLM"]
  emb["OpenRouter embeddings"]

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

The LangGraph support agent runs inside the API process. It retrieves policy chunks from Qdrant and calls operational tools only through the MCP server. Users, profiles, the incident manager, and the supplier directory are stored in TinyDB under `data/process/`. Inventory, reporting, and related transactional data live in Supabase Postgres. Redis is the Celery broker, a backend for agent memory in Docker, and the pub/sub channel for RFP SSE events.

## Tech stack

| Layer | Technology |
| --- | --- |
| Public website and backoffice | Next.js 16, React 19, TypeScript, Tailwind CSS 4 |
| API | FastAPI (Python 3.12), Uvicorn, SQLModel, TinyDB |
| Agent and RAG | LangGraph, Qdrant, Groq (OpenAI-compatible API), OpenRouter embeddings, `langchain-mcp-adapters` |
| MCP server | FastMCP + MCP Auth (`mcpauth`), OAuth-protected Streamable HTTP on port 8100 |
| Jobs | Celery, Redis, Flower, Prefect |
| Email | Resend (password reset) |
| Local orchestration | Docker Compose (`docker-compose.yml`, `docker-compose.dev.yml`) |

## Repository structure

```text
uis/website/                   Public Next.js site (:3000)
uis/backoffice/                Staff operations UI (:3001)
services/app/                  FastAPI application
services/incidents_analysis/   Shared CSV analysis logic
services/reporting/            Monthly reporting API
mcps/incidents-inventory-mcp/  OAuth-protected MCP server
data/pipelines/                LangGraph agent, RAG query, Prefect flow, RFP intake
data/process/                  RAG indexation and runtime data
data/raw/                      Source datasets
data/eval/                     Evaluation sets
packages/shared/               Shared Python validation (`healthcore_shared`)
src/                           Shared TypeScript utilities used by the backoffice
scripts/                       Seeds, RFP runners, sales-model training
docs/                          Design docs and the knowledge-base corpus
tests/                         API, pipeline, MCP, and security tests
```

Company briefing: [`CONTEXT.md`](./CONTEXT.md).

## Getting started

### Prerequisites

- Docker and Docker Compose
- [uv](https://docs.astral.sh/uv/) and Python 3.12 (for tests and running services on the host)
- Node.js 20 (only if you run the Next.js apps outside Compose)

### Environment

Copy the example file and fill in your own values. Do not commit `.env` or real keys.

```bash
cp .env.example .env
```

You will need a Groq key (`LLM_API_KEY`), an OpenRouter key (`EMBEDDING_API_KEY`) if you use the knowledge assistant, Supabase connection variables for inventory and reporting, and a Resend key if you want password-reset email. Compose-oriented defaults (Redis, Qdrant, API, and MCP URLs) are already in [`.env.example`](./.env.example).

Generate strong random values for `SECRET_KEY` and the service-client secrets (`AGENT_TOOL_CLIENT_SECRET`, `MCP_BACKEND_CLIENT_SECRET`) before running the agent or MCP server. With `SERVICE_CLIENTS_FROM_ENV=true` (the Compose default), the API registers those clients at startup.

### Run the stack with Docker

Production-like build (website on port 3000, backoffice on 3001, API on 8000, MCP on 8100):

```bash
docker compose up --build
# or: npm run docker:up
```

Hot-reload development overlay (also publishes Flower at `http://localhost:5555`):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
# or: npm run docker:dev
```

Check that the API and MCP server are up:

```bash
curl http://localhost:8000/health
curl http://localhost:8100/health
```

Then open [http://localhost:3000](http://localhost:3000) (website) and [http://localhost:3001](http://localhost:3001) (backoffice).

Redis and Qdrant stay on the Compose network and are not published on the host. After the stack is running, index the knowledge-base documents into Qdrant (needs valid embedding credentials):

```bash
uv run python -m data.process.rag
```

Optional seeds (from the repo root):

```bash
uv run python -m services.app.core.seed
uv run python -m services.app.core.inventory_seed
PYTHONPATH=packages/shared uv run python scripts/seed_incidents.py
```

### Local development without Compose

The API, MCP server, and UIs can also run on the host. Redis, Qdrant, and the worker still need to be available for the agent, memory, RFP SSE, and reporting.

```bash
# API
PYTHONPATH=packages/shared uv run python -m uvicorn services.app.main:app --reload

# MCP server (API already running on :8000)
PYTHONPATH=. uv run uvicorn incidents_inventory_mcp.app:app \
    --app-dir mcps/incidents-inventory-mcp --port 8100

# Public website
cd uis/website && npm install && npm run dev

# Backoffice (port 3001, so it does not collide with the website)
cd uis/backoffice && npm install && PORT=3001 npm run dev
```

## Testing

```bash
uv sync --group dev
uv run python -m pytest
```

Focused suites:

```bash
uv run python -m pytest tests/mcps -q
uv run python -m pytest tests/pipelines -q
```

Backoffice auth unit tests:

```bash
cd uis/backoffice && npm run test:auth
```

## Documentation

| Topic | Document |
| --- | --- |
| Company briefing | [`CONTEXT.md`](./CONTEXT.md) |
| Architecture proposal | [`docs/architecture/ARCHITECTURE_PROPOSAL.md`](./docs/architecture/ARCHITECTURE_PROPOSAL.md) |
| RAG design | [`docs/rag/rag-design.md`](./docs/rag/rag-design.md) |
| Agent graph and MCP transport | [`docs/rag/agent-graph.md`](./docs/rag/agent-graph.md) |
| MCP server | [`docs/mcp/mcp-server.md`](./docs/mcp/mcp-server.md), [`mcps/incidents-inventory-mcp/README.md`](./mcps/incidents-inventory-mcp/README.md) |
| Knowledge-base corpus | [`docs/company-knowledge-base/README.md`](./docs/company-knowledge-base/README.md) |
| RFP intake briefing and sample PDFs | [`docs/rfp-request/healthcore-BRIEFING.md`](./docs/rfp-request/healthcore-BRIEFING.md) |
| Incident manager | [`docs/incident-manager/CONTEXT-HealthCore.md`](./docs/incident-manager/CONTEXT-HealthCore.md) |
| Inventory | [`docs/inventory/CONTEXT-HealthCore.en.md`](./docs/inventory/CONTEXT-HealthCore.en.md) |
| Supplier directory | [`docs/supplier-directory/CONTEXT-HealthCore.md`](./docs/supplier-directory/CONTEXT-HealthCore.md) |
| Data pipelines | [`data/pipelines/PIPELINE_DESIGN.md`](./data/pipelines/PIPELINE_DESIGN.md) |
| Sales forecasting | [`docs/sales-forecasting/CONTEXT-healthcore.en.md`](./docs/sales-forecasting/CONTEXT-healthcore.en.md) |
| WebSocket chat | [`docs/real-time-comunication/websocket-part2-design.md`](./docs/real-time-comunication/websocket-part2-design.md) |
| RFP SSE | [`docs/real-time-notification/sse-part1-design.md`](./docs/real-time-notification/sse-part1-design.md) |
| Telemetry plan | [`docs/telemetry/telemetry-plan.md`](./docs/telemetry/telemetry-plan.md) |
| API and UI notes | [`services/README.md`](./services/README.md), [`uis/README.md`](./uis/README.md) |
| Docs index | [`docs/README.md`](./docs/README.md) |

## Author

[Ociel Gallardo](https://github.com/GallaGit)

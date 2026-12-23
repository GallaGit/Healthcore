# Free-tier production deploy (0 €)

Goal: run HealthCore in production **without paying anything**.

```
Browser ──► Vercel Hobby (uis/backoffice, Next.js)
              │  https / wss
              ▼
        Backend container  ── FastAPI :$PORT (public)
        (one image)        ── MCP server 127.0.0.1:8100 (internal)
                           ── Celery worker
              │        │           │
              ▼        ▼           ▼
        Supabase   Upstash     Qdrant Cloud
        Postgres   Redis       (vectors, RAG)
        (inventory,(Celery +   free 1 GB
        telemetry, agent
        RFP)       memory, SSE)
```

Local Docker Compose (`docker-compose.yml`) is **unchanged**; everything below is opt-in through environment variables.

> Spanish summary: [`README.es.md`](./README.es.md).

## 0. Read this first: where the backend can run for 0 €

The backend needs a Docker host with WebSocket support. Status checked on 2026-12-04:

| Host | Cost | Fits? |
| --- | --- | --- |
| **Hugging Face Docker Space** (CPU basic: 2 vCPU / 16 GB, port 7860) | **Needs a paid plan (PRO) to create a Docker Space.** HF docs: "Gradio and Docker Spaces … require a paid plan to create"; on a free account creation fails with HTTP 402. Static Spaces are the only free kind. | ❌ not 0 € unless you already have PRO |
| **Render** free web service (Docker, WebSockets OK) | 0 €, no card. 512 MB RAM, sleeps after 15 min without traffic (~1 min to wake), 750 h/month, ephemeral disk. | ⚠️ works, tight on RAM (see "Memory" below) |
| Koyeb free instance | 0 € but asks for a card; 512 MB / 0.1 vCPU, sleeps after 1 h | ⚠️ too small |
| Your VPS (Docker Compose, root `docker-compose.yml`) | depends on the VPS | ✅ no changes needed |

The image in `deploy/single-container/` is **host-agnostic** (it listens on `$PORT`, default `7860`): the same Dockerfile works on Hugging Face (if you have PRO), Render, Fly.io, Cloud Run, etc. The steps below say "backend host" and give the Render and Hugging Face specifics where they differ.

### Memory (important on 512 MB hosts)

Measured locally (idle): API ≈ 125 MB, MCP ≈ 70 MB, Celery worker ≈ 90 MB (+ ≈ 80 MB per prefork child). With `CELERY_POOL=solo` the total is ≈ 290 MB idle, but the agent / RFP processing can peak higher. If the host kills the container for memory:

1. `CELERY_POOL=solo` (already assumed in the Render values below).
2. `HC_ENABLE_WORKER=false` — RFP background tasks (intake, drafting, approval) will **not run**; chat, incidents, inventory keep working.
3. `HC_ENABLE_MCP=false` — the agent answers "unavailable" for live ticket/stock lookups.

## 1. Accounts (all free, no card unless noted)

| Service | Used for | Notes |
| --- | --- | --- |
| [Supabase](https://supabase.com) (already yours) | Postgres (inventory, telemetry, RFP) | Free projects **pause after 7 days of inactivity**; resume from the dashboard. |
| [Qdrant Cloud](https://cloud.qdrant.io) | RAG vectors | Free cluster (1 GB RAM / 4 GB disk). **Suspended after 1 week without use**, deleted ~4 weeks later. |
| [Upstash](https://console.upstash.com) | Redis (Celery broker/results, agent memory, RFP SSE) | Free: 500 K commands/month, 250 MB. |
| Backend host | API + MCP + worker | Render (or your VPS). See section 0. |
| [Vercel](https://vercel.com/signup) | Frontend | Hobby plan. Sign up with GitHub. |
| Groq + OpenRouter (already yours) | LLM + embeddings | Keep your existing keys. |

Never paste a key into chat, an issue or a commit. They go only into each platform's secret store (section 7).

## 2. Generate the new secrets (once, on your PC)

From the repo root (PowerShell or bash). Keep the outputs in a password manager.

```bash
# SECRET_KEY, TELEMETRY_INGEST_KEY, AGENT_TOOL_CLIENT_SECRET, MCP_BACKEND_CLIENT_SECRET (run 4 times)
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"

# OAUTH_JWT_PRIVATE_KEY_PEM (RS256 signing key; must be the same on every restart)
uv run python -c "from cryptography.hazmat.primitives import serialization as s; from cryptography.hazmat.primitives.asymmetric import rsa; k=rsa.generate_private_key(public_exponent=65537,key_size=2048); print(k.private_bytes(s.Encoding.PEM,s.PrivateFormat.PKCS8,s.NoEncryption()).decode())"
```

The PEM can be pasted as-is (multi-line) or on one line with literal `\n` between lines; both are accepted.

## 3. Qdrant Cloud

1. Create a free cluster; copy the **cluster URL** (`https://<id>.<region>.cloud.qdrant.io:6333`) and create an **API key**.
2. You will use them as `QDRANT_URL` and `QDRANT_API_KEY` (section 7).

## 4. Upstash Redis

1. Create a database (region close to the backend host), **TLS enabled** (default).
2. Copy the TCP URL: `rediss://default:<password>@<host>:6379`. This is `REDIS_URL`.
   * Celery needs `ssl_cert_reqs` on `rediss://` URLs; the app now adds `?ssl_cert_reqs=CERT_REQUIRED` itself, so paste the URL as Upstash gives it. (Agent memory and RFP SSE use redis-py, which validates certificates by default.)

### Command budget (500 K / month)

An idle Celery worker polls Redis with `BRPOP … 1` every second (≈ 2.6 M commands/month — it would blow the quota in days). The single-container entrypoint therefore sets:

* `CELERY_BROKER_POLLING_INTERVAL=30` → `BRPOP` blocks for 30 s (task latency is unchanged: a blocking pop wakes immediately when a task arrives). ≈ 90 K commands/month idle.
* `--without-gossip --without-mingle --without-heartbeat` on the worker (no periodic cluster chatter).

Outside the single container, set `CELERY_BROKER_POLLING_INTERVAL` yourself if you point Celery at Upstash. Real usage (chat memory, SSE, tasks) adds commands; check Upstash's dashboard in the first week. If you run out, use `HC_ENABLE_WORKER=false` or move to Upstash's pay-as-you-go (paid) — or any Redis on your VPS.

## 5. Index the knowledge base once into Qdrant Cloud

The collection is empty on a new cluster, so RAG answers "no context" until you index. Run this **once from your PC** (it reads `docs/company-knowledge-base/` and calls your embedding provider). Set the variables only for this shell session (do not write them to a committed file):

```powershell
# PowerShell, from the repo root
$env:QDRANT_URL = "https://<id>.<region>.cloud.qdrant.io:6333"
$env:QDRANT_API_KEY = "<qdrant-api-key>"
$env:EMBEDDING_API_KEY = "<openrouter-key>"
$env:EMBEDDING_API_URL = "https://openrouter.ai/api/v1"
$env:EMBEDDING_MODEL = "<same model as in the backend>"
$env:EMBEDDING_DIM = "2048"        # must match the backend
$env:RAG_COLLECTION = "healthcore_knowledge"
uv run python -m data.process.rag
```

It prints chunk statistics when done. It is idempotent (deterministic point ids), so re-running updates instead of duplicating. The backend must use the **same** `EMBEDDING_MODEL`, `EMBEDDING_DIM` and `RAG_COLLECTION`.

## 6. Backend host

### Option A — Render (0 €, recommended): Blueprint `render.yaml`

The repo root has a [Render Blueprint](https://render.com/docs/blueprint-spec) (`render.yaml`): one **free** Docker web service `healthcore-api` built from `deploy/single-container/Dockerfile` (context `.`), health check `/health`, auto-deploy on every commit to `main`. It already sets the 512 MB-friendly defaults (`CELERY_POOL=solo`, `CELERY_CONCURRENCY=1`, one uvicorn worker, no Flower, `APP_ENV=production`, `ALLOW_PUBLIC_REGISTRATION=false`, `BOOTSTRAP_SEED_DEMO_DATA=true`, Groq/OpenRouter base URLs). Every secret is declared with `sync: false`: the file contains **no values**.

1. Render → **New → Blueprint** → connect GitHub and pick `GallaGit/Healthcore` (branch `main`, so merge the deploy PR first). Render reads `render.yaml`.
2. Render asks for each `sync: false` variable once: paste the values from section 7 (you generate/copy them yourself; never through chat). For `CORS_ORIGINS` / `FRONTEND_BASE_URL` use a temporary value (e.g. `https://example.invalid`) until Vercel exists (section 8).
3. **Apply**. The first Docker build takes several minutes. The service URL is `https://healthcore-api-<suffix>.onrender.com` (Render injects `PORT` and `RENDER_EXTERNAL_URL`; the entrypoint uses the latter as `OAUTH_ISSUER_URL`).
4. Later changes to secrets: service → **Environment** (Render ignores `sync: false` keys on Blueprint re-syncs). Changing a variable triggers a redeploy.

Manual alternative (no Blueprint): New → Web Service → Docker, Dockerfile `deploy/single-container/Dockerfile`, context `.`, instance **Free**, health check `/health`, then add the same variables.

**Cold start**: the free instance sleeps after 15 min without traffic and takes ~1 min to wake. Optional (free): a monitor such as UptimeRobot or cron-job.org hitting `https://<backend>/health` every 10–14 min keeps it awake (one service always on ≈ 744 h < 750 free h/month). It costs Upstash commands (≈ 30 s Celery polling continues), still inside 500 K/month.

### Option B — Hugging Face Docker Space (needs PRO)

1. Create a Space: SDK **Docker**, blank, hardware **CPU basic**. Add the Secrets/Variables of section 7 under *Settings*.
2. From a clone of this repo (committed state only):
   ```bash
   deploy/single-container/sync_space.sh <hf-user>/<space-name>
   ```
   Git asks for your HF username and a write token. The script exports only git-tracked files and refuses to push anything that looks like `.env`, `*.pem` or audit files.
3. Public URL: `https://<hf-user>-<space-name>.hf.space` (`OAUTH_ISSUER_URL` defaults to `https://$SPACE_HOST`).

### What the container does

`deploy/single-container/entrypoint.sh` starts, in order: the API on `0.0.0.0:$PORT`, then (once `/health` answers) the MCP server on `127.0.0.1:8100`, then the Celery worker. MCP and the worker are restarted if they crash; if the API dies the container exits so the host restarts it. `SIGTERM` is forwarded to all processes. Runs as uid 1000; writable data lives under `/home/user/app/data/process/` (ephemeral).

Internal wiring (defaults set by the entrypoint; only the issuer is public):

| Variable | Value in the single container | Why |
| --- | --- | --- |
| `OAUTH_ISSUER_URL` | **public** URL of the backend (`https://…`) | `iss` of service tokens and the OIDC discovery document |
| `MCP_AUTH_ISSUER_URL` | `http://127.0.0.1:$PORT` | MCP fetches discovery over loopback |
| `MCP_AUTH_JWKS_URI` | `http://127.0.0.1:$PORT/.well-known/jwks.json` | JWKS over loopback |
| `MCP_BACKEND_URL` | `http://127.0.0.1:$PORT` | MCP → API calls |
| `AGENT_TOOL_API_URL` | `http://127.0.0.1:$PORT` | agent → API token endpoint |
| `MCP_SERVER_URL` | `http://127.0.0.1:8100/mcp` | agent → MCP |
| `MCP_RESOURCE_URL` | `http://127.0.0.1:8100/mcp` | token `aud`; must be identical for agent and MCP (it already is) |
| `MCP_ALLOWED_HOSTS` / `_ORIGINS` | defaults (loopback allowed) | DNS-rebinding protection stays on |
| `SERVICE_CLIENTS_FROM_ENV` | `true` | registers `langgraph-agent` and `mcp-server` at every start |
| `AGENT_MEMORY_BACKEND` | `redis` | agent memory in Upstash |

Flower is **not** started (optional monitoring UI, it would also cost Redis commands). Prefect needs no server here: `data/pipelines/pipeline.py` is only a library imported in-process by the reporting task/router (no Prefect server or `PREFECT_API_URL` is configured). The MCP port is never exposed publicly.

## 7. Environment variables

`✱` = required. **Secret** = use the platform's secret store (HF *Secrets*, Render *Environment → secret*, Vercel *sensitive*). Placeholders only — never commit real values.

### Backend (Render env vars / HF Space Secrets & Variables)

| Variable | Kind | Value / notes |
| --- | --- | --- |
| `SECRET_KEY` ✱ | Secret | long random (section 2); signs user JWTs |
| `OAUTH_JWT_PRIVATE_KEY_PEM` ✱ | Secret | PEM from section 2. Without it the key regenerates on each restart (service tokens still work, users' sessions are unaffected, but keep it fixed) |
| `AGENT_TOOL_CLIENT_SECRET` ✱ | Secret | random; agent identity (`AGENT_TOOL_CLIENT_ID` defaults to `langgraph-agent`) |
| `MCP_BACKEND_CLIENT_SECRET` ✱ | Secret | random; MCP identity (`MCP_BACKEND_CLIENT_ID` defaults to `mcp-server`) |
| `TELEMETRY_INGEST_KEY` ✱ | Secret | random; required when `APP_ENV=production` |
| `APP_ENV` ✱ | Variable | `production` (hides `/docs`) |
| `ALLOW_PUBLIC_REGISTRATION` | Variable | `false` (recommended) — then create users with the bootstrap admin below |
| `DATABASE_URL` ✱ | Secret | Supabase *Transaction pooler* URI, password percent-encoded. (Or `SUPABASE_DB_HOST/PORT/NAME/USER/PASSWORD`) |
| `REDIS_URL` ✱ | Secret | Upstash `rediss://default:<pw>@<host>:6379` |
| `QDRANT_URL` ✱ | Variable | `https://<id>.<region>.cloud.qdrant.io:6333` |
| `QDRANT_API_KEY` ✱ | Secret | Qdrant Cloud key (new variable) |
| `RAG_COLLECTION` | Variable | `healthcore_knowledge` |
| `LLM_API_KEY` ✱ | Secret | Groq |
| `LLM_API_URL` / `LLM_MODEL` ✱ | Variable | `https://api.groq.com/openai/v1` / your model |
| `EMBEDDING_API_KEY` ✱ | Secret | OpenRouter |
| `EMBEDDING_API_URL` / `EMBEDDING_MODEL` / `EMBEDDING_DIM` ✱ | Variable | same values used when indexing (section 5) |
| `CORS_ORIGINS` ✱ | Variable | exact Vercel origin(s), comma-separated, no trailing slash: `https://<project>.vercel.app` (replaces the localhost defaults) |
| `CORS_ORIGIN_REGEX` | Variable | optional, for Vercel previews: `https://<project>-[a-z0-9-]+\.vercel\.app` |
| `FRONTEND_BASE_URL` ✱ | Variable | `https://<project>.vercel.app` (password-reset links) |
| `RESEND_API_KEY` / `EMAIL_FROM` | Secret / Variable | only if password reset e-mails are needed |
| `BOOTSTRAP_ADMIN_EMAIL` | Variable | opt-in: admin user recreated at every start |
| `BOOTSTRAP_ADMIN_PASSWORD` | Secret | ≥ 8 chars; used only when the user does not exist yet |
| `BOOTSTRAP_ADMIN_NAME` | Variable | optional display name |
| `BOOTSTRAP_SEED_DEMO_DATA` | Variable | `true` to re-seed suppliers + historical incidents (TinyDB) at every start |
| `OAUTH_ISSUER_URL` | Variable | public backend URL; auto-filled on HF (`SPACE_HOST`) and Render (`RENDER_EXTERNAL_URL`), set it elsewhere |
| `CELERY_BROKER_POLLING_INTERVAL` | Variable | default `30` in the entrypoint (seconds) |
| `CELERY_POOL` / `CELERY_CONCURRENCY` | Variable | `solo` for 512 MB hosts (Render); default `prefork`/`2` |
| `HC_ENABLE_WORKER` / `HC_ENABLE_MCP` | Variable | default `true`; `false` to save RAM (see section 0) |
| `PORT` | — | provided by the host (HF: 7860) |

### Frontend (Vercel → Project Settings → Environment Variables)

| Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_HEALTHCORE_API_URL` ✱ | `https://<backend-host>` — **no trailing slash** |
| `NEXT_PUBLIC_TELEMETRY_ENDPOINT` | `https://<backend-host>/telemetry/events` |
| `NEXT_PUBLIC_TRACKER_API_URL` | `https://playground.4geeks.com/tracker/api/v1` (default; only the tracker view) |

`NEXT_PUBLIC_*` values are inlined at build time: changing one requires a redeploy. Nothing secret goes in Vercel.

## 8. Frontend on Vercel

1. *Add New → Project* → import `GallaGit/Healthcore`.
2. **Root Directory**: `uis/backoffice`. Framework preset: Next.js (auto).
3. Keep **"Include source files outside of the Root Directory in the Build Step"** enabled (Settings → General; it is on by default). It is required: `components/dashboard/Hito2Playground.tsx` imports `../../../../src/{types,utils}` and `next.config.ts` sets `experimental.externalDir`.
4. Build/Install commands: defaults (`npm install`, `npm run build` → `next build --webpack`). No `vercel.json` is needed.
5. Add the Vercel variables above, deploy, and copy the production URL.
6. Go back to the backend: set `CORS_ORIGINS` and `FRONTEND_BASE_URL` to that URL (plus `CORS_ORIGIN_REGEX` for previews) and restart/redeploy the backend.

Verified in this repo: `next build --webpack` succeeds with `NEXT_PUBLIC_HEALTHCORE_API_URL=https://…`; the chat WebSocket URL is derived from the API URL (`https://` → `wss://`, `lib/services/agentChatWs.ts`) and the RFP stream uses `fetch` on the same base URL (`lib/services/rfpSse.ts`), so both work over HTTPS without changes.

## 9. Final verification

```bash
BACKEND=https://<backend-host>
curl -s $BACKEND/health                                   # {"status":"ok",...}
curl -s $BACKEND/.well-known/openid-configuration         # "issuer" must equal OAUTH_ISSUER_URL
curl -s $BACKEND/.well-known/jwks.json                    # one RS256 key
curl -s -o /dev/null -w "%{http_code}\n" $BACKEND/docs    # 404 in production
curl -s -i -X OPTIONS $BACKEND/health \
  -H "Origin: https://<project>.vercel.app" -H "Access-Control-Request-Method: GET" | grep -i access-control-allow-origin
```

Then in the Vercel URL: log in with the bootstrap admin → open the compliance chat (WebSocket connects, a knowledge question returns an answer with sources → Qdrant + embeddings OK) → ask for a ticket/stock lookup (→ MCP + Supabase OK) → upload an incidents CSV → submit a test RFP from `docs/rpf-request/rfp-requests/healthcore/` and watch the status update live (→ Celery + Upstash + SSE OK). In the backend logs you should see `Service client 'langgraph-agent' registered from env` and `Bootstrap admin created`.

## 10. Free-tier limitations and what is lost on restart

* **Sleep**: Render free sleeps after 15 min idle and takes ~1 min to wake (the first request / WebSocket connect is slow). HF CPU basic sleeps after 48 h idle. Optionally ping `/health` every ~10 min from a free uptime monitor (Render's 750 h/month is enough for one always-on service).
* **Ephemeral disk**: every restart, redeploy or wake starts from an empty `data/process/`.

| Data | Where | After restart |
| --- | --- | --- |
| Users registered at runtime, profiles, password-reset tokens | TinyDB `data/process/auth` | **Lost.** The bootstrap admin is recreated; other users must be re-created (or use `BOOTSTRAP_*`) |
| Service clients (agent, MCP) | TinyDB | Re-registered automatically (`SERVICE_CLIENTS_FROM_ENV`) |
| RS256 signing key | env `OAUTH_JWT_PRIVATE_KEY_PEM` | Stable (that is why it is mandatory) |
| Suppliers and incidents created in the app (incident manager) | TinyDB | **Lost** unless `BOOTSTRAP_SEED_DEMO_DATA=true` (restores only the seed data) |
| LangGraph SQLite checkpoints (RFP approval interrupts) | `data/process/rfp/*.db` | **Lost**: RFP tickets stay in Supabase but a human-approval step that was waiting can no longer be resumed |
| Chat sessions and `MemorySaver` conversation state | process memory | **Lost** (also on every API restart) |
| In-process rate-limit counters, TTL caches | process memory | Reset |
| Inventory, telemetry, RFP tickets/documents | Supabase | Kept |
| Agent memory | Upstash Redis | Kept |
| Vectors | Qdrant Cloud | Kept |

Options if that is not enough: (a) accept it for a portfolio demo; (b) run the backend on a VPS with the root `docker-compose.yml`, which has volumes for all of this; (c) a paid persistent disk (Render disk, HF persistent storage); (d) a future change moving users/suppliers/incidents from TinyDB to Supabase.
* **Telemetry from the browser**: the backoffice does not send `X-Telemetry-Ingest-Key`, so with `APP_ENV=production` its events are rejected (401). It is fire-and-forget and the UI keeps working; this is existing behaviour, not caused by the free tier.
* **Quotas**: Upstash 500 K commands/month; Qdrant and Supabase pause when idle (see section 1); Render 750 h/month and 512 MB RAM.

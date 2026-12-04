# Despliegue de producción gratis (0 €) — resumen en español

Guía completa en inglés: [`README.md`](./README.md). Aquí solo lo esencial.

**Arquitectura**: frontend `uis/backoffice` en **Vercel Hobby**; backend (FastAPI + servidor MCP + worker Celery) en **un solo contenedor** (`deploy/single-container/`); **Supabase** (Postgres), **Upstash** (Redis, `rediss://`) y **Qdrant Cloud** (vectores). El `docker-compose.yml` local no cambia.

**Aviso importante (4 dic 2026)**: crear un *Docker Space* en Hugging Face **requiere plan PRO** (con cuenta gratis da error 402), así que ya no es 0 €. El mismo contenedor funciona en **Render (plan gratis, sin tarjeta)**: 512 MB de RAM, se duerme a los 15 min sin tráfico (tarda ~1 min en despertar). Si falta RAM: `CELERY_POOL=solo`, o `HC_ENABLE_WORKER=false` (sin tareas RFP en segundo plano).

## Pasos
1. Crear cuentas gratis: Qdrant Cloud, Upstash, Render (o tu VPS) y Vercel. Supabase, Groq y OpenRouter ya los tienes.
2. Generar secretos nuevos en tu PC (`SECRET_KEY`, `TELEMETRY_INGEST_KEY`, `AGENT_TOOL_CLIENT_SECRET`, `MCP_BACKEND_CLIENT_SECRET` y la clave PEM `OAUTH_JWT_PRIVATE_KEY_PEM`; comandos en el README en inglés, sección 2). **Nunca por el chat**: solo en el gestor de secretos de cada plataforma.
3. Crear el clúster de Qdrant Cloud (URL + API key) y la base de Upstash (URL `rediss://…`).
4. **Indexar la base de conocimiento una vez** desde tu PC contra Qdrant Cloud: `uv run python -m data.process.rag` con `QDRANT_URL`, `QDRANT_API_KEY`, `EMBEDDING_*` y `RAG_COLLECTION` en variables de entorno de esa sesión (sección 5).
5. Crear el servicio en Render: Docker, Dockerfile `deploy/single-container/Dockerfile`, contexto `.`, health check `/health`, y cargar las variables (tabla en la sección 7).
6. Crear el proyecto en Vercel: Root Directory `uis/backoffice`, dejar activada la opción "Include source files outside of the Root Directory", variables `NEXT_PUBLIC_HEALTHCORE_API_URL=https://<backend>` (sin barra final) y `NEXT_PUBLIC_TELEMETRY_ENDPOINT`.
7. Volver al backend y poner `CORS_ORIGINS` y `FRONTEND_BASE_URL` con la URL de Vercel; reiniciar.
8. Verificar con la lista de la sección 9 (health, login, chat por WebSocket, consulta MCP, RFP con SSE).

## Qué se pierde al reiniciar (disco efímero)
Usuarios creados en la app, proveedores/incidencias creados en la app, checkpoints de LangGraph (aprobaciones RFP en espera), sesiones de chat. **No se pierde**: inventario/telemetría/RFP (Supabase), memoria del agente (Upstash), vectores (Qdrant), la clave RS256 (va en variable) ni las identidades de servicio (se re-registran al arrancar). Con `BOOTSTRAP_ADMIN_EMAIL` + `BOOTSTRAP_ADMIN_PASSWORD` se recrea el admin en cada arranque.

## Límites del plan gratis
Suspensión por inactividad (Render 15 min; Qdrant y Supabase ~1 semana), Upstash 500 K comandos/mes (el contenedor ya reduce el sondeo de Celery a 30 s), 512 MB de RAM en Render.

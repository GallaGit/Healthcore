# Despliegue de producción gratis (0 €) — Render + Vercel

Guía completa en inglés: [`README.md`](./README.md) (comandos, tablas y detalles). Aquí, el camino paso a paso.

**Arquitectura**: backoffice `uis/backoffice` en **Vercel Hobby**; backend (FastAPI + servidor MCP + worker Celery) en **un solo contenedor Docker** en **Render, plan Free** (definido en `render.yaml`, en la raíz); **Supabase** (Postgres), **Upstash** (Redis `rediss://`) y **Qdrant Cloud** (vectores). LLM con **Groq**, embeddings con **OpenRouter**, correo con **Resend**. El `docker-compose.yml` local no cambia.

**Memoria (512 MB en Render)**: `render.yaml` ya fija `CELERY_POOL=solo`, `CELERY_CONCURRENCY=1`, un solo worker de uvicorn y sin Flower (~290 MB en reposo). Si aun así falta RAM: `HC_ENABLE_WORKER=false` (sin tareas RFP en segundo plano).

## Pasos
1. **Cuentas gratis** (las creas tú): Render, Upstash, Qdrant Cloud, Supabase, Groq, OpenRouter, Resend y Vercel. En Render y Vercel, entra con GitHub y da acceso al repo `GallaGit/Healthcore`.
2. **Secretos nuevos** generados en tu PC (`SECRET_KEY`, `TELEMETRY_INGEST_KEY`, `AGENT_TOOL_CLIENT_SECRET`, `MCP_BACKEND_CLIENT_SECRET`, `BOOTSTRAP_ADMIN_PASSWORD` y la clave PEM `OAUTH_JWT_PRIVATE_KEY_PEM`; comandos en la sección 2 del README en inglés). **Nunca por el chat**: solo en el panel de cada plataforma.
3. **Qdrant Cloud**: crear clúster free → URL + API key. **Upstash**: crear base Redis → URL `rediss://…`. **Supabase**: copiar la URI del *Transaction pooler* (contraseña codificada) → `DATABASE_URL`.
4. **Indexar la base de conocimiento una vez** desde tu PC contra Qdrant Cloud: `uv run python -m data.process.rag` con `QDRANT_URL`, `QDRANT_API_KEY`, `EMBEDDING_*` y `RAG_COLLECTION` en variables de esa sesión (sección 5).
5. **Fusionar la PR del despliegue en `main`** (Render despliega desde `main`).
6. **Render → New → Blueprint** → elegir `GallaGit/Healthcore`. Render lee `render.yaml` y te pide cada variable `sync: false`: pega los valores. En `CORS_ORIGINS` y `FRONTEND_BASE_URL` pon de momento `https://example.invalid`. **Apply** y espera el primer build (varios minutos). Copia la URL `https://healthcore-api-….onrender.com`.
7. **Vercel → Add New → Project** → importar `GallaGit/Healthcore`:
   - Root Directory: `uis/backoffice` (Next.js automático).
   - Dejar **activada** "Include source files outside of the Root Directory in the Build Step" (obligatorio: `Hito2Playground` importa de `src/`).
   - Variables: `NEXT_PUBLIC_HEALTHCORE_API_URL=https://<url-de-render>` (sin barra final) y `NEXT_PUBLIC_TELEMETRY_ENDPOINT=https://<url-de-render>/telemetry/events`. Se incrustan al compilar: si cambian, hay que volver a desplegar.
   - Deploy y copiar la URL `https://<proyecto>.vercel.app`.
8. **Ajustar CORS** en Render → Environment: `CORS_ORIGINS=https://<proyecto>.vercel.app` y `FRONTEND_BASE_URL` con la misma URL (opcional `CORS_ORIGIN_REGEX` para previews). Guardar → Render redepliega.
9. **Verificar** (sección 9): `/health` responde, `/.well-known/openid-configuration` tiene el issuer de Render, `/docs` da 404, login con el admin bootstrap, chat por WebSocket con fuentes (Qdrant), consulta de ticket/stock (MCP + Supabase), CSV de incidencias y una RFP de prueba con estado en vivo (Celery + Upstash + SSE).

## Arranque en frío
Render Free se duerme a los **15 min sin tráfico** y tarda **~1 min** en despertar (la primera petición o el WebSocket tardan). Opcional y gratis: un monitor (UptimeRobot, cron-job.org) que llame a `https://<url-de-render>/health` cada 10–14 min lo mantiene despierto (un servicio siempre encendido ≈ 744 h < 750 h gratis/mes).

## Qué se pierde al reiniciar (disco efímero; también al despertar o redesplegar)
- Usuarios creados en la app, perfiles y tokens de reseteo (TinyDB) → el admin bootstrap se recrea.
- Proveedores/incidencias creados en la app → `BOOTSTRAP_SEED_DEMO_DATA=true` restaura solo los datos demo.
- Checkpoints de LangGraph (aprobaciones RFP en espera), sesiones de chat, contadores de rate-limit y cachés.

**No se pierde**: inventario/telemetría/RFP (Supabase), memoria del agente (Upstash), vectores (Qdrant), la clave RS256 (va en variable) ni las identidades de servicio (se re-registran al arrancar).

## Límites del plan gratis
Render 512 MB y 750 h/mes; Upstash 500 K comandos/mes (sondeo de Celery a 30 s); Qdrant y Supabase se pausan tras ~1 semana sin uso.

# HealthCore — single-container backend for free-tier hosts.
#
# One image runs three processes (see entrypoint.sh):
#   * FastAPI API         -> public, $PORT (default 7860, the Hugging Face default)
#   * MCP server          -> 127.0.0.1:8100, internal only
#   * Celery worker       -> no port (talks to Redis)
#
# Build context = repository root:
#   docker build -f deploy/single-container/Dockerfile -t healthcore-single .
#
# Hugging Face Docker Spaces need the Dockerfile at the root of the Space repo;
# deploy/single-container/sync_space.sh assembles that for you.
#
# Runs as uid 1000 (HF requirement; harmless elsewhere). The disk is ephemeral
# on these hosts: see deploy/README.md ("What is lost on restart").
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_NATIVE_TLS=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv \
    && useradd -m -u 1000 user

ENV HOME=/home/user \
    APP_HOME=/home/user/app
WORKDIR /home/user/app

# Same payload as services/Dockerfile.prod (no UI, no docs beyond telemetry).
COPY --chown=user pyproject.toml ./
COPY --chown=user packages/shared ./packages/shared
COPY --chown=user services ./services
COPY --chown=user scripts ./scripts
COPY --chown=user data ./data
COPY --chown=user mcps ./mcps
COPY --chown=user docs/telemetry ./docs/telemetry
COPY --chown=user deploy/single-container/entrypoint.sh /usr/local/bin/healthcore-entrypoint

RUN uv pip install --system . \
    && sed -i 's/\r$//' /usr/local/bin/healthcore-entrypoint \
    && chmod +x /usr/local/bin/healthcore-entrypoint \
    && mkdir -p data/process/auth data/process/rfp data/process/suppliers data/process/incidents \
    && chown -R user:user /home/user

USER user

ENV PYTHONPATH=/home/user/app:/home/user/app/packages/shared \
    PORT=7860

EXPOSE 7860

# /health is unauthenticated (API liveness).
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT','7860'), timeout=4)"

CMD ["healthcore-entrypoint"]

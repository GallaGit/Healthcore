#!/usr/bin/env bash
# Process manager for the single-container deployment (API + MCP + Celery).
#
# * The API is the main process: if it exits the container exits (the host
#   restarts it). MCP and the Celery worker are respawned if they crash.
# * SIGTERM/SIGINT (docker stop, host redeploy) are forwarded to every child.
# * Internal hops use 127.0.0.1; only $PORT is public. Values already present
#   in the environment (Space secrets/variables) always win over the defaults
#   below.
#
# Toggles (default true): HC_ENABLE_MCP, HC_ENABLE_WORKER — turn a process off
# on very small hosts (without the worker, RFP background tasks never run;
# without MCP the agent answers "unavailable" for live ticket/stock lookups).
set -uo pipefail

log() { printf '[healthcore-entrypoint] %s\n' "$*"; }

: "${PORT:=7860}"
: "${MCP_PORT:=8100}"
API_INTERNAL="http://127.0.0.1:${PORT}"

# --- Internal wiring (single container) ------------------------------------
export AGENT_TOOL_API_URL="${AGENT_TOOL_API_URL:-$API_INTERNAL}"
export MCP_BACKEND_URL="${MCP_BACKEND_URL:-$API_INTERNAL}"
export MCP_SERVER_URL="${MCP_SERVER_URL:-http://127.0.0.1:${MCP_PORT}/mcp}"
# `aud` of the agent's token; any stable identifier works, internal URL is fine.
export MCP_RESOURCE_URL="${MCP_RESOURCE_URL:-http://127.0.0.1:${MCP_PORT}/mcp}"
# MCP fetches discovery + JWKS from the API over loopback.
export MCP_AUTH_ISSUER_URL="${MCP_AUTH_ISSUER_URL:-$API_INTERNAL}"
export MCP_AUTH_JWKS_URI="${MCP_AUTH_JWKS_URI:-${API_INTERNAL}/.well-known/jwks.json}"
export SERVICE_CLIENTS_FROM_ENV="${SERVICE_CLIENTS_FROM_ENV:-true}"
# Service identities registered at startup from <PREFIX>_CLIENT_ID/_SECRET
# (the secrets themselves must come from the host's secret store).
export AGENT_TOOL_CLIENT_ID="${AGENT_TOOL_CLIENT_ID:-langgraph-agent}"
export MCP_BACKEND_CLIENT_ID="${MCP_BACKEND_CLIENT_ID:-mcp-server}"
export AGENT_MEMORY_BACKEND="${AGENT_MEMORY_BACKEND:-redis}"
# Fewer idle BRPOP polls => fits Upstash free (500K commands/month).
export CELERY_BROKER_POLLING_INTERVAL="${CELERY_BROKER_POLLING_INTERVAL:-30}"

# Public issuer: explicit OAUTH_ISSUER_URL, else what the host tells us
# (Hugging Face: SPACE_HOST, Render: RENDER_EXTERNAL_URL).
if [[ -z "${OAUTH_ISSUER_URL:-}" && -n "${SPACE_HOST:-}" ]]; then
  export OAUTH_ISSUER_URL="https://${SPACE_HOST}"
elif [[ -z "${OAUTH_ISSUER_URL:-}" && -n "${RENDER_EXTERNAL_URL:-}" ]]; then
  export OAUTH_ISSUER_URL="${RENDER_EXTERNAL_URL}"
fi
if [[ -z "${OAUTH_ISSUER_URL:-}" ]]; then
  log "WARNING: OAUTH_ISSUER_URL is not set; set it to the public URL of this service."
fi
if [[ -z "${OAUTH_JWT_PRIVATE_KEY_PEM:-}" ]]; then
  log "WARNING: OAUTH_JWT_PRIVATE_KEY_PEM unset: the RS256 key is regenerated on every restart."
fi

enabled() { case "${1,,}" in 0|false|no|off) return 1 ;; *) return 0 ;; esac; }

CHILD_PIDS=()
SHUTTING_DOWN=0

shutdown() {
  local code="${1:-0}"
  [[ "$SHUTTING_DOWN" == 1 ]] && return
  SHUTTING_DOWN=1
  log "stopping (exit ${code})"
  if ((${#CHILD_PIDS[@]})); then
    kill -TERM "${CHILD_PIDS[@]}" 2>/dev/null
    # Give children a few seconds to exit cleanly, then force.
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      local alive=0
      for p in "${CHILD_PIDS[@]}"; do kill -0 "$p" 2>/dev/null && alive=1; done
      ((alive)) || break
      sleep 1
    done
    kill -KILL "${CHILD_PIDS[@]}" 2>/dev/null
  fi
  wait 2>/dev/null
  exit "$code"
}
trap 'shutdown 0' TERM INT

# supervise NAME CMD...: run CMD, respawn when it dies (back-off up to 30 s).
supervise() {
  local name="$1"; shift
  (
    local child=0 delay=2 started
    trap '[[ $child -gt 0 ]] && kill -TERM "$child" 2>/dev/null; wait "$child" 2>/dev/null; exit 0' TERM INT
    while true; do
      started=$SECONDS
      "$@" &
      child=$!
      wait "$child"
      local code=$?
      ((SECONDS - started > 60)) && delay=2
      log "${name} exited (${code}); restarting in ${delay}s"
      sleep "$delay" &
      wait $!
      ((delay < 30)) && delay=$((delay * 2))
    done
  ) &
  CHILD_PIDS+=("$!")
}

# --- API (public, single worker: chat sessions/LangGraph state are in-process)
log "starting API on 0.0.0.0:${PORT}"
uvicorn services.app.main:app --host 0.0.0.0 --port "${PORT}" --workers 1 \
  --proxy-headers --forwarded-allow-ips='*' &
API_PID=$!
CHILD_PIDS+=("$API_PID")

# MCP fetches the API's OIDC discovery when it builds its app: wait for /health.
wait_for_api() {
  python - "$API_INTERNAL/health" <<'PY'
import sys, time, urllib.request
deadline = time.time() + 180
while time.time() < deadline:
    try:
        urllib.request.urlopen(sys.argv[1], timeout=3)
        sys.exit(0)
    except Exception:
        time.sleep(1)
sys.exit(1)
PY
}

if enabled "${HC_ENABLE_MCP:-true}"; then
  if wait_for_api; then
    log "starting MCP server on 127.0.0.1:${MCP_PORT} (internal only)"
    supervise mcp uvicorn incidents_inventory_mcp.app:app \
      --app-dir "${APP_HOME:-$PWD}/mcps/incidents-inventory-mcp" \
      --host 127.0.0.1 --port "${MCP_PORT}"
  else
    log "ERROR: API did not become healthy; MCP not started"
  fi
else
  log "HC_ENABLE_MCP=false: MCP server disabled"
fi

if enabled "${HC_ENABLE_WORKER:-true}"; then
  log "starting Celery worker"
  # Gossip/mingle/heartbeat only matter with several workers and cost Redis
  # commands (Upstash free = 500K/month).
  # CELERY_POOL=solo runs tasks in the worker process itself (no child
  # processes, ~80 MB less RAM): the right choice for 512 MB hosts.
  CELERY_POOL="${CELERY_POOL:-prefork}"
  worker_pool_args=(--pool="${CELERY_POOL}")
  [[ "${CELERY_POOL}" == "solo" ]] || worker_pool_args+=(--concurrency="${CELERY_CONCURRENCY:-2}")
  supervise worker celery -A services.app.tasks.celery_app:celery_app worker \
    --loglevel="${CELERY_LOGLEVEL:-info}" \
    "${worker_pool_args[@]}" \
    --without-gossip --without-mingle --without-heartbeat
else
  log "HC_ENABLE_WORKER=false: Celery worker disabled"
fi

# Block on the API; a trapped signal interrupts `wait` and runs shutdown.
wait "$API_PID"
code=$?
log "API exited (${code})"
shutdown "$code"

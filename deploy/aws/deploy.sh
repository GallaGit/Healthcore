#!/usr/bin/env bash
# HealthCore — deploy script executed ON the EC2 instance by SSM Run Command
# (sent by .github/workflows/aws-ec2-cicd.yml). Runs as root.
#
#   bash deploy.sh ghcr.io/gallagit/healthcore-api:<git-sha>
#
# 1. Reads every SecureString under /healthcore/prod/ from SSM Parameter Store
#    and writes them to /etc/healthcore/env (root only, chmod 600).
# 2. Optionally logs in to GHCR with /healthcore/ghcr/token (private package).
# 3. Pulls the image, replaces the container, waits for /health.
# 4. Optional HTTPS: if /etc/healthcore/domain exists, runs Caddy in front.
#
# Secret values are NEVER printed: no `set -x`, no cat of the env file.
set -euo pipefail
set +x
umask 077

IMAGE="${1:?usage: deploy.sh <image[:tag]>}"
# Region: explicit AWS_REGION, else the instance region from IMDSv2, else eu-west-1.
detect_region() {
  local token
  token="$(curl -fsS -X PUT http://169.254.169.254/latest/api/token \
    -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null)" || return 1
  curl -fsS -H "X-aws-ec2-metadata-token: ${token}" \
    http://169.254.169.254/latest/meta-data/placement/region 2>/dev/null
}
REGION="${AWS_REGION:-$(detect_region || echo eu-west-1)}"
ENV_DIR=/etc/healthcore
ENV_FILE="$ENV_DIR/env"
NAME=healthcore-api
HOST_PORT=80          # public HTTP port when Caddy is not used
APP_PORT=7860         # port the container listens on ($PORT default in the image)

log() { printf '[healthcore-deploy] %s\n' "$*"; }

[[ "$(id -u)" == 0 ]] || { log "must run as root"; exit 1; }
command -v aws >/dev/null || { log "aws CLI not found"; exit 1; }
command -v docker >/dev/null || { log "docker not found"; exit 1; }
command -v python3 >/dev/null || { log "python3 not found"; exit 1; }

install -d -m 700 "$ENV_DIR"

# --- 1. Parameters -> env file ------------------------------------------------
log "reading parameters under /healthcore/prod/ (values are not shown)"
tmp_json="$(mktemp)"; tmp_env="$(mktemp "$ENV_DIR/env.XXXXXX")"
trap 'rm -f "$tmp_json" "$tmp_env"' EXIT
aws ssm get-parameters-by-path --region "$REGION" --path /healthcore/prod/ \
  --recursive --with-decryption --output json > "$tmp_json"

# Convert JSON to KEY=VALUE lines. Real newlines (e.g. a PEM pasted as-is)
# become the two characters \n, which the app accepts for the signing key.
python3 - "$tmp_json" "$tmp_env" <<'PY'
import json, re, sys
src, dst = sys.argv[1], sys.argv[2]
# The AWS CLI prints one JSON document per page when results are paginated
# (GetParametersByPath returns at most 10 per page), so decode them all.
raw = open(src).read()
dec, idx, params = json.JSONDecoder(), 0, []
while idx < len(raw):
    while idx < len(raw) and raw[idx].isspace():
        idx += 1
    if idx >= len(raw):
        break
    obj, idx = dec.raw_decode(raw, idx)
    params.extend(obj.get("Parameters", []))
lines, names = [], []
for p in params:
    name = p["Name"].rsplit("/", 1)[-1]
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", name):
        continue
    value = p["Value"].replace("\r\n", "\n").replace("\n", "\\n")
    lines.append(f"{name}={value}")
    names.append(name)
if not lines:
    sys.exit("no parameters found under /healthcore/prod/")
# Non-secret defaults (same as render.yaml) unless overridden in Parameter Store.
defaults = {
    "APP_ENV": "production",
    "ALLOW_PUBLIC_REGISTRATION": "false",
    "CELERY_POOL": "solo",
    "CELERY_CONCURRENCY": "1",
    "CELERY_BROKER_POLLING_INTERVAL": "30",
    "HC_ENABLE_MCP": "true",
    "HC_ENABLE_WORKER": "true",
    "RAG_COLLECTION": "healthcore_knowledge",
    "LLM_API_URL": "https://api.groq.com/openai/v1",
    "EMBEDDING_API_URL": "https://openrouter.ai/api/v1",
    "BOOTSTRAP_SEED_DEMO_DATA": "true",
    "WEB_CONCURRENCY": "1",
    "PORT": "7860",
}
for k, v in defaults.items():
    if k not in names:
        lines.append(f"{k}={v}")
open(dst, "w").write("\n".join(lines) + "\n")
print(f"{len(names)} parameters written: " + ", ".join(sorted(names)))  # names only
PY
chmod 600 "$tmp_env"
mv -f "$tmp_env" "$ENV_FILE"
chown root:root "$ENV_FILE"

# --- 2. Optional GHCR login (only if the package is private) -------------------
if token="$(aws ssm get-parameter --region "$REGION" --name /healthcore/ghcr/token \
      --with-decryption --query Parameter.Value --output text 2>/dev/null)"; then
  user="$(aws ssm get-parameter --region "$REGION" --name /healthcore/ghcr/username \
      --query Parameter.Value --output text 2>/dev/null || echo gallagit)"
  printf '%s' "$token" | docker login ghcr.io -u "$user" --password-stdin >/dev/null
  unset token
  log "logged in to ghcr.io"
else
  log "no /healthcore/ghcr/token: assuming the GHCR package is public"
fi

# --- 3. Pull and restart ------------------------------------------------------
log "pulling $IMAGE"
docker pull "$IMAGE"

use_caddy=0
[[ -s "$ENV_DIR/domain" ]] && use_caddy=1

docker rm -f "$NAME" >/dev/null 2>&1 || true
run_args=(--detach --name "$NAME" --restart unless-stopped
          --env-file "$ENV_FILE" --memory 800m
          --security-opt no-new-privileges:true)
if [[ "$use_caddy" == 1 ]]; then
  run_args+=(--publish "127.0.0.1:8000:${APP_PORT}")   # only Caddy reaches it
else
  run_args+=(--publish "${HOST_PORT}:${APP_PORT}")
fi
docker run "${run_args[@]}" "$IMAGE" >/dev/null
log "container started"

# --- 4. Optional Caddy (automatic HTTPS with Let's Encrypt) -------------------
if [[ "$use_caddy" == 1 ]]; then
  domain="$(tr -d '[:space:]' < "$ENV_DIR/domain")"
  install -d -m 755 /etc/caddy
  printf '%s {\n  reverse_proxy 127.0.0.1:8000\n}\n' "$domain" > /etc/caddy/Caddyfile
  docker rm -f healthcore-caddy >/dev/null 2>&1 || true
  docker run --detach --name healthcore-caddy --restart unless-stopped --network host \
    --volume /etc/caddy/Caddyfile:/etc/caddy/Caddyfile:ro \
    --volume caddy_data:/data --volume caddy_config:/config caddy:2 >/dev/null
  log "caddy started for $domain"
  check_url="https://${domain}/health"
else
  check_url="http://127.0.0.1:${HOST_PORT}/health"
fi

# --- Health check -------------------------------------------------------------
for _ in $(seq 1 36); do
  if curl -fsS -o /dev/null "$check_url" 2>/dev/null || curl -fsS -o /dev/null "http://127.0.0.1:8000/health" 2>/dev/null; then
    log "healthy: /health answered"
    docker image prune -f >/dev/null || true
    exit 0
  fi
  sleep 5
done
log "ERROR: /health did not answer in time; last container logs:"
docker logs --tail 50 "$NAME" 2>&1 || true
exit 1

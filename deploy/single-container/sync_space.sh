#!/usr/bin/env bash
# Publish the current *committed* tree to a Hugging Face Docker Space.
#
#   deploy/single-container/sync_space.sh <hf-user-or-org>/<space-name>
#
# Run it yourself from a clone of the repo; Git will ask for your HF username
# and an access token (write scope) the first time. Nothing is read from .env
# and no token is stored by this script.
#
# Only files tracked by git are exported (`git archive`), so an untracked .env,
# audit report, auth store or *.pem can never end up in the Space repo.
set -euo pipefail

SPACE_ID="${1:?usage: $0 <hf-user-or-org>/<space-name>}"
ROOT="$(git rev-parse --show-toplevel)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

git clone "https://huggingface.co/spaces/${SPACE_ID}" "$WORK/space"
# Replace the Space contents entirely (keep .git).
find "$WORK/space" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +

git -C "$ROOT" archive HEAD \
  pyproject.toml packages/shared services scripts data mcps docs/telemetry \
  deploy/single-container \
  | tar -x -C "$WORK/space"
cp "$ROOT/deploy/single-container/Dockerfile" "$WORK/space/Dockerfile"
cp "$ROOT/deploy/single-container/hf-space-README.md" "$WORK/space/README.md"

cd "$WORK/space"
# Belt and braces: refuse to push anything that looks like a secret.
if git add -A && git diff --cached --name-only | grep -Eiq '(^|/)\.env($|\.)|\.pem$|\.key$|audit|auth\.json'; then
  echo "Refusing to push: a secret-looking file is staged:" >&2
  git diff --cached --name-only | grep -Ei '(^|/)\.env($|\.)|\.pem$|\.key$|audit|auth\.json' >&2
  exit 1
fi
if git diff --cached --quiet; then
  echo "Nothing to publish (Space already up to date)."
  exit 0
fi
git commit -q -m "Sync from GallaGit/Healthcore @ $(git -C "$ROOT" rev-parse --short HEAD)"
git push origin HEAD:main
echo "Pushed. Watch the build in the Space's 'Logs' tab."

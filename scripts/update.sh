#!/usr/bin/env bash
# Periodic/on-demand update: catalog -> sync -> build, and push to Hugging Face only when files changed.
#   scripts/update.sh            # update local datasets (push if HF_REPO_ID is set)
#   scripts/update.sh --force    # rebuild (and push) even if nothing changed
# Env: TERMCAT_DATA_DIR (default <repo>/data), HF_REPO_ID, HF_TOKEN.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
DATA="${TERMCAT_DATA_DIR:-$REPO/data}"
mkdir -p "$DATA/logs"
LOG="$DATA/logs/update-$(date +%Y%m%d-%H%M%S).log"

exec 9>"$DATA/.update.lock"
if ! flock -n 9; then
  echo "another update is running (lock $DATA/.update.lock)" >&2
  exit 75
fi

ARGS=(update --data-dir "$DATA" "$@")
[[ -n "${HF_REPO_ID:-}" ]] && ARGS+=(--push)
uv run --frozen termcat "${ARGS[@]}" 2>&1 | tee "$LOG"
exit "${PIPESTATUS[0]}"

#!/usr/bin/env bash
# Periodic/on-demand update: catalog -> sync -> build.
#   scripts/update.sh            # update local datasets
#   scripts/update.sh --force    # rebuild even if nothing changed
# Env: TERMCAT_DATA_DIR (default <repo>/data). Optional: HF_REPO_ID (and HF_TOKEN) to also push to Hugging Face.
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

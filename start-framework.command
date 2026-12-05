#!/usr/bin/env bash
# Double-clickable launcher: make sure llama.cpp is serving, then open Pi.
#
# - If a healthy llama.cpp server is already running, it is reused and left running.
# - If this launcher starts the server, it stops it again when Pi exits.
# - Pi starts in $LEVE_WORKSPACE (default: your home folder).
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR" || exit 1

pause_and_exit() {
  echo ""
  read -r -p "Press Enter to close this window..." _ || true
  exit "$1"
}

if [ ! -f config/leve.env ]; then
  echo "No configuration found. Run this once in Terminal:"
  echo "  ./setup.sh configure"
  pause_and_exit 1
fi

set -a
# shellcheck disable=SC1091
. config/leve.env
set +a

echo "Starting leve-agentic-framework..."
if ! output="$(bash scripts/start-llama.sh start 2>&1)"; then
  echo "$output"
  pause_and_exit 1
fi
echo "$output"

state="$(printf '%s\n' "$output" | sed -n 's/^LEVE_LLAMA_STATE=//p' | tail -n 1)"
url="$(printf '%s\n' "$output" | sed -n 's/^LEVE_LLAMA_URL=//p' | tail -n 1)"

# Pi's built-in llama.cpp provider reads this variable instead of its default port.
export LLAMA_BASE_URL="$url"

cd "${LEVE_WORKSPACE:-$HOME}" || exit 1
echo "Launching Pi in $(pwd)..."
pi "$@"
status=$?

if [ "$state" = "started" ]; then
  echo ""
  bash "$REPO_DIR/scripts/start-llama.sh" stop
else
  echo ""
  echo "llama.cpp was already running before this launch, so it was left running."
fi
exit "$status"

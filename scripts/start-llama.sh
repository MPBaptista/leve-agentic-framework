#!/usr/bin/env bash
# Start the llama.cpp router for LEVE, or reuse one that is already healthy.
#
#   scripts/start-llama.sh start    reuse a healthy server, or start one
#   scripts/start-llama.sh stop     stop the server only if this script started it
#   scripts/start-llama.sh status   report what is listening on the configured port
#
# Output contract (parsed by start-framework.command):
#   LEVE_LLAMA_STATE=reused|started
#   LEVE_LLAMA_URL=http://HOST:PORT
#
# It never kills processes it did not start. If the port is taken by something
# that does not answer /health, it fails instead of guessing.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CONFIG="$REPO_DIR/config/leve.env"
if [ -f "$CONFIG" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$CONFIG"
  set +a
fi

HOST="${LEVE_HOST:-127.0.0.1}"
PORT="${LEVE_PORT:-8080}"
MODELS_DIR="${LEVE_MODELS_DIR:-$HOME/models}"
MAX_LOADED="${LEVE_MAX_LOADED_MODELS:-1}"
CONTEXT="${LEVE_CONTEXT:-32768}"
BIN="${LEVE_LLAMA_BIN:-llama-server}"
LOG_DIR="${LEVE_LOG_DIR:-$REPO_DIR/logs}"
START_TIMEOUT="${LEVE_START_TIMEOUT:-120}"
URL="http://$HOST:$PORT"
PIDFILE="$LOG_DIR/llama-server.pid"
LOGFILE="$LOG_DIR/llama-server.log"

# Expand a leading ~ in the models directory (the config file stores it literally).
case "$MODELS_DIR" in "~"*) MODELS_DIR="$HOME${MODELS_DIR#\~}" ;; esac

healthy() { curl -fsS -m 2 "$URL/health" >/dev/null 2>&1; }
port_open() { nc -z -w 1 "$HOST" "$PORT" >/dev/null 2>&1; }

owned_pid() {
  # Prints the PID we recorded, only if that process is still a llama-server.
  [ -f "$PIDFILE" ] || return 1
  local pid
  pid="$(cat "$PIDFILE")"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null || return 1
  ps -p "$pid" -o command= 2>/dev/null | grep -q "$(basename "$BIN")" || return 1
  printf '%s\n' "$pid"
}

cmd_status() {
  if healthy; then
    echo "llama.cpp is healthy at $URL"
  elif port_open; then
    echo "port $PORT is in use, but $URL/health does not answer: not a llama.cpp server we can use"
    return 1
  else
    echo "nothing is listening on $URL"
    return 1
  fi
}

cmd_start() {
  echo "LEVE_LLAMA_URL=$URL"
  if healthy; then
    echo "reusing the llama.cpp server already running at $URL"
    echo "LEVE_LLAMA_STATE=reused"
    return 0
  fi
  if port_open; then
    echo "error: port $PORT is used by another process that is not a healthy llama.cpp server." >&2
    echo "Stop it, or set LEVE_PORT to a free port in config/leve.env." >&2
    return 1
  fi
  if ! command -v "$BIN" >/dev/null 2>&1; then
    echo "error: '$BIN' not found. Install llama.cpp or set LEVE_LLAMA_BIN (see README)." >&2
    return 1
  fi
  if [ ! -d "$MODELS_DIR" ]; then
    echo "error: models directory not found: $MODELS_DIR (set LEVE_MODELS_DIR)." >&2
    return 1
  fi

  mkdir -p "$LOG_DIR"
  echo "starting llama.cpp router (log: $LOGFILE)"
  # Router mode: no --model flag. Models are discovered from --models-dir and loaded on demand.
  nohup "$BIN" \
    --models-dir "$MODELS_DIR" \
    --models-autoload \
    --models-max "$MAX_LOADED" \
    --jinja \
    -fa on \
    -ctk q8_0 -ctv q8_0 \
    -ngl 99 \
    -c "$CONTEXT" \
    -b 1024 -ub 512 \
    --slots \
    --host "$HOST" \
    --port "$PORT" \
    >"$LOGFILE" 2>&1 &
  local pid=$!
  echo "$pid" >"$PIDFILE"

  local waited=0
  until healthy; do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "error: llama.cpp exited during startup. Last log lines:" >&2
      tail -n 20 "$LOGFILE" >&2 || true
      rm -f "$PIDFILE"
      return 1
    fi
    if [ "$waited" -ge "$START_TIMEOUT" ]; then
      echo "error: llama.cpp did not become healthy within ${START_TIMEOUT}s; see $LOGFILE" >&2
      kill "$pid" 2>/dev/null || true
      rm -f "$PIDFILE"
      return 1
    fi
    sleep 1
    waited=$((waited + 1))
  done
  echo "llama.cpp is healthy after ${waited}s (pid $pid)"
  echo "LEVE_LLAMA_STATE=started"
}

cmd_stop() {
  local pid
  if ! pid="$(owned_pid)"; then
    echo "no llama.cpp server started by LEVE is running; nothing to stop"
    rm -f "$PIDFILE"
    return 0
  fi
  echo "stopping llama.cpp started by LEVE (pid $pid)"
  kill -TERM "$pid" 2>/dev/null || true
  for _ in $(seq 1 10); do
    kill -0 "$pid" 2>/dev/null || break
    sleep 1
  done
  rm -f "$PIDFILE"
}

case "${1:-start}" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  status) cmd_status ;;
  *) echo "usage: $0 {start|stop|status}" >&2; exit 2 ;;
esac

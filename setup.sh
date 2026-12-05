#!/usr/bin/env bash
# leve-agentic-framework setup. Safe to run more than once.
#
#   ./setup.sh configure   choose the models and the llama.cpp port (writes config/leve.env)
#   ./setup.sh check       verify prerequisites and what is installed (exit 1 on failure)
#   ./setup.sh install     register this repo with Pi and merge the Pi settings
#   ./setup.sh uninstall   unregister this repo from Pi
#   ./setup.sh project DIR add the project policy block to DIR/AGENTS.md
#
# Works on macOS (Bash 3.2) and Linux. Nothing here writes personal paths into the repo:
# the only absolute paths are written into your Pi configuration, at install time.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_FILE="$REPO_DIR/config/leve.env"
AGENT_DIR="${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}"

die() { echo "error: $*" >&2; exit 1; }
say() { echo "$*"; }

usage() {
  sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
}

load_config() {
  if [ -f "$CONFIG_FILE" ]; then
    set -a
    # shellcheck disable=SC1090
    . "$CONFIG_FILE"
    set +a
  fi
}

list_gguf() {
  # Prints one model name per line (file name without .gguf), top level of the directory only.
  local dir="$1" f
  for f in "$dir"/*.gguf; do
    [ -e "$f" ] || continue
    f="$(basename "$f")"
    printf '%s\n' "${f%.gguf}"
  done
}

cmd_configure() {
  local models_dir="${LEVE_MODELS_DIR:-$HOME/models}"
  local port="${LEVE_PORT:-8080}"
  local deep="" light=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --models-dir) models_dir="$2"; shift 2 ;;
      --port) port="$2"; shift 2 ;;
      --deep) deep="$2"; shift 2 ;;
      --light) light="$2"; shift 2 ;;
      *) die "unknown option: $1" ;;
    esac
  done
  models_dir="${models_dir/#\~/$HOME}"
  [ -d "$models_dir" ] || die "models directory not found: $models_dir"

  local names
  names="$(list_gguf "$models_dir")"
  [ -n "$names" ] || die "no .gguf files directly inside $models_dir"

  if [ -z "$deep" ] || [ -z "$light" ]; then
    [ -t 0 ] || die "--deep and --light are required when not running interactively"
    say "Models in $models_dir:"
    local i=0 name
    while IFS= read -r name; do
      i=$((i + 1))
      printf '  [%d] %s\n' "$i" "$name"
    done <<EOF
$names
EOF
    [ -n "$deep" ] || { printf 'Index for the DEEP model (planner, main session): '; read -r idx; deep="$(echo "$names" | sed -n "${idx}p")"; }
    [ -n "$light" ] || { printf 'Index for the LIGHT model (scout and worker): '; read -r idx; light="$(echo "$names" | sed -n "${idx}p")"; }
  fi
  for m in "$deep" "$light"; do
    [ -n "$m" ] || die "a model was not selected"
    [ -f "$models_dir/$m.gguf" ] || die "not found: $models_dir/$m.gguf"
  done

  mkdir -p "$REPO_DIR/config"
  cat >"$CONFIG_FILE" <<EOF
# Local configuration written by ./setup.sh configure. Not committed (see .gitignore).
LEVE_PROVIDER=llama.cpp
LEVE_HOST=127.0.0.1
LEVE_PORT=$port
LEVE_MODELS_DIR=$models_dir
LEVE_DEEP_MODEL=$deep
LEVE_LIGHT_MODEL=$light
LEVE_MAX_LOADED_MODELS=1
LEVE_CONTEXT=32768
LEVE_LLAMA_BIN=llama-server
EOF
  say "wrote $CONFIG_FILE"
  say "  deep  (planner, main session): $deep"
  say "  light (scout, worker):         $light"
  say "Next: ./setup.sh install"
}

cmd_check() {
  load_config
  python3 "$REPO_DIR/scripts/doctor.py"
}

cmd_install() {
  load_config
  command -v pi >/dev/null 2>&1 || die "pi is not installed. See the README for the tested version."
  [ -f "$CONFIG_FILE" ] || die "no configuration yet. Run ./setup.sh configure first."

  remove_dangling_links

  local installed
  installed="$(pi list 2>/dev/null || true)"
  if [[ "$installed" == *"npm:pi-subagents"* ]]; then
    say "pi-subagents already installed"
  else
    say "installing pi-subagents"
    pi install npm:pi-subagents
  fi

  say "registering this repository with Pi (skills, prompts and the guard extension)"
  pi install "$REPO_DIR"

  say "merging LEVE settings into $AGENT_DIR"
  python3 "$REPO_DIR/scripts/configure_pi.py" \
    --agent-dir "$AGENT_DIR" \
    --repo "$REPO_DIR" \
    --provider "${LEVE_PROVIDER:-llama.cpp}" \
    --light "${LEVE_LIGHT_MODEL:-}"

  say ""
  say "Installed. Next steps:"
  say "  1. ./setup.sh check          (confirm everything is green)"
  say "  2. ./start-framework.command (or: scripts/start-llama.sh start && pi)"
  say "  3. python3 evals/run_evals.py --model ${LEVE_PROVIDER:-llama.cpp}/${LEVE_LIGHT_MODEL:-<model>}"
}

remove_dangling_links() {
  # Earlier versions symlinked skills and prompts into ~/.agents and ~/.pi/agent.
  # Remove only links that point nowhere and share a name with a file in this repo.
  local f name link
  for f in "$REPO_DIR"/skills/*/; do
    name="$(basename "$f")"
    link="$HOME/.agents/skills/$name"
    if [ -L "$link" ] && [ ! -e "$link" ]; then
      rm "$link"
      say "removed dangling link: $link"
    fi
  done
  for f in "$REPO_DIR"/prompts/*.md; do
    [ -e "$f" ] || continue
    name="$(basename "$f")"
    link="$AGENT_DIR/prompts/$name"
    if [ -L "$link" ] && [ ! -e "$link" ]; then
      rm "$link"
      say "removed dangling link: $link"
    fi
  done
}

cmd_uninstall() {
  command -v pi >/dev/null 2>&1 || die "pi is not installed"
  pi remove "$REPO_DIR"
  say "removed this repository from Pi. pi-subagents and your other settings were left alone."
}

cmd_project() {
  local target="${1:-}"
  [ -n "$target" ] || die "usage: ./setup.sh project DIR"
  [ -d "$target" ] || die "not a directory: $target"
  python3 "$REPO_DIR/scripts/project_policy.py" "$target/AGENTS.md" "$REPO_DIR/templates/AGENTS.project.md"
}

case "${1:-help}" in
  configure) shift; cmd_configure "$@" ;;
  check) shift; cmd_check "$@" ;;
  install) shift; cmd_install "$@" ;;
  uninstall) shift; cmd_uninstall "$@" ;;
  project) shift; cmd_project "$@" ;;
  help|-h|--help) usage ;;
  *) usage; exit 2 ;;
esac

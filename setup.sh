#!/usr/bin/env bash
# leve-agentic-framework setup. Safe to run more than once.
#
#   ./setup.sh configure   set optional light model, subagent limits, workspace (writes config/leve.env)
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
  # Load config/leve.env without clobbering variables already set in the environment.
  [ -f "$CONFIG_FILE" ] || return 0
  local line key value current
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line#"${line%%[![:space:]]*}"}"
    [ -n "$line" ] || continue
    case "$line" in \#*) continue ;; esac
    case "$line" in *=*) ;; *) continue ;; esac
    key="${line%%=*}"
    value="${line#*=}"
    key="${key%"${key##*[![:space:]]}"}"
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    case "$value" in
      \"*\") value="${value#\"}"; value="${value%\"}" ;;
      \'*\') value="${value#\'}"; value="${value%\'}" ;;
    esac
    eval "current=\${$key-}"
    if [ -z "$current" ]; then export "$key=$value"; fi
  done < "$CONFIG_FILE"
}

cmd_configure() {
  python3 "$REPO_DIR/scripts/configure_leve.py" "$@"
}

cmd_check() {
  load_config
  python3 "$REPO_DIR/scripts/doctor.py"
}

cmd_install() {
  load_config
  command -v pi >/dev/null 2>&1 || die "pi is not installed. See the README for the tested version."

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
    --light "${LEVE_LIGHT_MODEL:-}" \
    --concurrency "${LEVE_SUBAGENT_CONCURRENCY:-1}" \
    --timeout-ms "${LEVE_SUBAGENT_TIMEOUT_MS:-900000}"

  say ""
  say "Installed. Next steps:"
  say "  1. ./setup.sh check          (confirm everything is green)"
  say "  2. start Pi in your project (pi, or ./start-framework.command)"
  say "  3. choose the main session model in Pi; deep roles inherit it"
  say "  4. python3 evals/eval_runner.py --model <provider>/<model>"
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

#!/usr/bin/env bash
# Double-clickable launcher: open Pi in the configured workspace.
# Pi owns model providers and inference servers; LEVE does not start them.
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR" || exit 1

# Load config if present, letting existing environment variables win.
if [ -f config/leve.env ]; then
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
  done < config/leve.env
fi

cd "${LEVE_WORKSPACE:-$HOME}" || exit 1
echo "Starting leve-agentic-framework in $(pwd)..."
pi "$@"

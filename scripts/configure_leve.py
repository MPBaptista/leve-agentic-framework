#!/usr/bin/env python3
"""Write config/leve.env with LEVE-specific settings.

Pi owns model providers, endpoints, and model discovery (via Pi's own models
configuration). LEVE does not configure inference servers or providers. The
main session model is chosen per session in Pi; reviewer and oracle inherit it.
This script only records the optional light model for scout/worker, subagent
limits, and the launcher workspace.

Existing keys that this script does not manage are preserved. Old backend and
provider keys from earlier versions are removed.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import leveconfig  # noqa: E402

CONFIG_REL = Path("config") / "leve.env"

# Keys from the earlier backend/provider design. Pi itself owns this setup now.
OBSOLETE_KEYS = (
    "LEVE_BACKEND",
    "LEVE_PROVIDER",
    "LEVE_DEEP_PROVIDER",
    "LEVE_LIGHT_PROVIDER",
    "LEVE_DEEP_MODEL",
    "LEVE_HOST",
    "LEVE_PORT",
    "LEVE_SERVER_URL",
    "LEVE_API",
    "LEVE_API_KEY",
    "LEVE_MODELS_DIR",
    "LEVE_MAX_LOADED_MODELS",
    "LEVE_CONTEXT",
    "LEVE_MAX_TOKENS",
    "LEVE_LLAMA_BIN",
    "LEVE_LLAMA_EXTRA_ARGS",
    "LEVE_LOG_DIR",
    "LEVE_START_TIMEOUT",
    "LEVE_ALLOW_NETWORK",
)


def update_env_text(text: str, updates: dict) -> str:
    """Update KEY=VALUE lines, keeping comments and unrelated settings."""
    lines = text.splitlines()
    seen = set()
    out = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                if updates[key] is None:
                    seen.add(key)
                    continue
                out.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out.append(line)
    for key, value in updates.items():
        if key not in seen and value is not None:
            out.append(f"{key}={value}")
    return "\n".join(out).rstrip("\n") + "\n"


def main(argv=None) -> int:
    repo = leveconfig.repo_dir()
    config_path = repo / CONFIG_REL
    existing = leveconfig.parse_env_file(config_path)
    cur = dict(leveconfig.DEFAULTS)
    cur.update(existing)

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--light", help="Pi model reference for scout/worker (provider/model); empty = inherit session model")
    parser.add_argument("--concurrency", help="max concurrent subagent children (1 = sequential)")
    parser.add_argument("--timeout-ms", help="subagent timeout in milliseconds")
    parser.add_argument("--workspace", help="folder Pi opens in when launched via start-framework.command")
    args = parser.parse_args(argv)

    updates = {key: None for key in OBSOLETE_KEYS}
    updates["LEVE_LIGHT_MODEL"] = args.light if args.light is not None else cur["LEVE_LIGHT_MODEL"]
    updates["LEVE_SUBAGENT_CONCURRENCY"] = args.concurrency or cur["LEVE_SUBAGENT_CONCURRENCY"] or "1"
    updates["LEVE_SUBAGENT_TIMEOUT_MS"] = args.timeout_ms or cur["LEVE_SUBAGENT_TIMEOUT_MS"] or "900000"
    updates["LEVE_WORKSPACE"] = args.workspace if args.workspace is not None else cur["LEVE_WORKSPACE"]

    example = repo / "config" / "leve.env.example"
    if config_path.exists():
        text = config_path.read_text(encoding="utf-8")
    elif example.is_file():
        text = example.read_text(encoding="utf-8")
    else:
        text = "# Local configuration. Not committed (see .gitignore).\n"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(update_env_text(text, updates), encoding="utf-8")
    try:
        os.chmod(config_path, 0o600)
    except OSError:
        pass

    print(f"wrote {config_path}")
    print(f"  light model (scout, worker): {updates['LEVE_LIGHT_MODEL'] or 'inherit session model'}")
    print(f"  deep model (main/reviewer/oracle): chosen per session in Pi")
    print(f"  concurrency: {updates['LEVE_SUBAGENT_CONCURRENCY']}, timeout ms: {updates['LEVE_SUBAGENT_TIMEOUT_MS']}")
    print("Next: ./setup.sh install")
    return 0


if __name__ == "__main__":
    sys.exit(main())

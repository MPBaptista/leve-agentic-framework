#!/usr/bin/env python3
"""Merge the LEVE settings into the user's Pi configuration.

What it owns (and nothing else):
  settings.json
    subagents.agentOverrides.{worker,scout,reviewer,oracle}.{model,tools}
    subagents.defaultSubagentOnlyExtensions   (adds the leve-guard path)
  extensions/subagent/config.json
    maxSubagentDepth, timeoutMs

Every other key is left as it was. A timestamped backup is written before any
change, and running the script twice changes nothing the second time.

Why these keys: pi-subagents reads its per-role model and tool settings from
settings.json and its limits from extensions/subagent/config.json. A file named
subagents.json is not read by pi-subagents, so earlier setups silently ignored it.
"""

import argparse
import copy
import json
import shutil
import sys
import time
from pathlib import Path

ROLE_TOOLS = {
    # Read-only roles cannot edit or run commands, enforced by the runtime.
    "scout": "read,grep,find,ls",
    "reviewer": "read,grep,find,ls",
    "oracle": "read,grep,find,ls",
    # The worker is the only role that edits files and runs commands.
    "worker": "read,bash,edit,write,grep,find,ls",
}
# Scout and worker are the cheap, fast tier. Reviewer and oracle reuse the main
# (deep) model, so with one model loaded at a time they do not force a swap.
LIGHT_ROLES = ("scout", "worker")
INHERIT_ROLES = ("reviewer", "oracle")
GUARD_SUFFIX = "extensions/leve-guard/index.js"


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    return json.loads(text) if text else {}


def merged(settings: dict, args) -> dict:
    out = copy.deepcopy(settings)
    sub = out.setdefault("subagents", {})
    overrides = sub.setdefault("agentOverrides", {})
    for role, tools in ROLE_TOOLS.items():
        entry = overrides.setdefault(role, {})
        entry["tools"] = tools.split(",")  # pi-subagents requires an array of strings
        if role in LIGHT_ROLES:
            if args.light:
                entry["model"] = f"{args.provider}/{args.light}"
        elif role in INHERIT_ROLES:
            entry["model"] = "inherit"

    guard = str(Path(args.repo) / GUARD_SUFFIX)
    existing = [p for p in sub.get("defaultSubagentOnlyExtensions", []) if not p.endswith(GUARD_SUFFIX)]
    sub["defaultSubagentOnlyExtensions"] = existing + [guard]
    return out


def merged_subagent_config(current: dict) -> dict:
    out = copy.deepcopy(current)
    out["maxSubagentDepth"] = 1  # workers cannot spawn further subagents
    out["timeoutMs"] = 900000  # 15 minutes per run; local models are slow
    return out


def write_with_backup(path: Path, data: dict, stamp: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(f"{path.name}.leve-backup-{stamp}"))
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent-dir", required=True, help="Pi agent directory, usually ~/.pi/agent")
    parser.add_argument("--repo", required=True, help="absolute path of this repository")
    parser.add_argument("--provider", default="llama.cpp")
    parser.add_argument("--light", default="", help="lightweight model id, without .gguf")
    parser.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    args = parser.parse_args(argv)

    agent_dir = Path(args.agent_dir).expanduser()
    settings_path = agent_dir / "settings.json"
    subagent_cfg_path = agent_dir / "extensions" / "subagent" / "config.json"

    settings_before = load_json(settings_path)
    settings_after = merged(settings_before, args)
    cfg_before = load_json(subagent_cfg_path)
    cfg_after = merged_subagent_config(cfg_before)

    changes = []
    if settings_after != settings_before:
        changes.append(str(settings_path))
    if cfg_after != cfg_before:
        changes.append(str(subagent_cfg_path))

    if not changes:
        print("Pi configuration already up to date; nothing to change.")
        return 0

    for path in changes:
        print(f"{'would update' if args.dry_run else 'updating'}: {path}")
    if args.dry_run:
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    if settings_after != settings_before:
        write_with_backup(settings_path, settings_after, stamp)
    if cfg_after != cfg_before:
        write_with_backup(subagent_cfg_path, cfg_after, stamp)
    print("done. Backups were written next to each changed file (*.leve-backup-*).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

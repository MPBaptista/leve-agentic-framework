#!/usr/bin/env python3
"""Check that this machine can run leve-agentic-framework. Exit 1 if a required check fails.

Run it through ./setup.sh check. It only reads state: it never starts or stops anything.
Pi is the only integration; model providers and endpoints are configured in Pi.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import leveconfig  # noqa: E402

REPO = leveconfig.repo_dir()
results = []  # (status, label, detail) where status is PASS, WARN or FAIL


def check(status, label, detail=""):
    results.append((status, label, detail))


def agent_dir() -> Path:
    return Path(os.environ.get("PI_CODING_AGENT_DIR", Path.home() / ".pi" / "agent")).expanduser()


def load_json(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8").strip()
        return json.loads(text) if text else {}
    except (OSError, ValueError):
        return {}


def main() -> int:
    if sys.version_info >= (3, 9):
        check("PASS", "python3 >= 3.9", sys.version.split()[0])
    else:
        check("FAIL", "python3 >= 3.9", sys.version.split()[0])

    pi = shutil.which("pi")
    if pi:
        version = subprocess.run([pi, "--version"], capture_output=True, text=True).stdout.strip()
        check("PASS", "pi on PATH", version or pi)
    else:
        check("FAIL", "pi on PATH", "install Pi (see README)")

    config = leveconfig.load(REPO)
    config_file = REPO / "config" / "leve.env"
    if config_file.is_file():
        check("PASS", "config/leve.env", "present")
    else:
        check("WARN", "config/leve.env", "not set; defaults apply (run ./setup.sh configure)")

    light = leveconfig.light_model(config)
    if light:
        check("PASS", "light model (scout, worker)", light)
    else:
        check("PASS", "light model (scout, worker)", "inherit session model")

    settings = load_json(agent_dir() / "settings.json")
    overrides = settings.get("subagents", {}).get("agentOverrides", {})
    session_model = settings.get("defaultModel")
    if session_model:
        provider = settings.get("defaultProvider", "")
        check("PASS", "Pi default session model", f"{provider}/{session_model}".lstrip("/"))
    else:
        check("WARN", "Pi default session model", "not set; choose a model in Pi")

    expected_light = light or "inherit"
    for role in ("worker", "scout"):
        found = overrides.get(role, {}).get("model")
        if found == expected_light:
            check("PASS", f"{role} model", expected_light)
        else:
            check("WARN", f"{role} model", f"found {found!r}; run ./setup.sh install")
    for role in ("reviewer", "oracle"):
        found = overrides.get(role, {}).get("model")
        if found == "inherit":
            check("PASS", f"{role} inherits the session model", "inherit")
        else:
            check("WARN", f"{role} inherits the session model", f"found {found!r}; run ./setup.sh install")

    pi_pkgs = ""
    if pi:
        try:
            pi_pkgs = subprocess.run([pi, "list"], capture_output=True, text=True, timeout=15).stdout
        except (OSError, subprocess.SubprocessError):
            pi_pkgs = ""
    if "npm:pi-subagents" in pi_pkgs:
        check("PASS", "pi-subagents installed", "npm:pi-subagents")
    else:
        check("FAIL", "pi-subagents installed", "run ./setup.sh install")
    if str(REPO) in pi_pkgs:
        check("PASS", "this repository registered with Pi", str(REPO))
    else:
        check("FAIL", "this repository registered with Pi", "run ./setup.sh install")

    sub = settings.get("subagents", {})
    guard_on = any(p.endswith("extensions/leve-guard/index.js") for p in sub.get("defaultSubagentOnlyExtensions", []))
    if guard_on:
        check("PASS", "guard extension reaches subagent children", "defaultSubagentOnlyExtensions")
    else:
        check("WARN", "guard extension reaches subagent children", "run ./setup.sh install")

    sub_cfg = load_json(agent_dir() / "extensions" / "subagent" / "config.json")
    if sub_cfg:
        check(
            "PASS",
            "subagent limits",
            f"concurrency={sub_cfg.get('globalConcurrencyLimit', 'default')}, timeoutMs={sub_cfg.get('timeoutMs', 'default')}",
        )

    for link_dir, label in (
        (Path.home() / ".agents" / "skills", "~/.agents/skills"),
        (agent_dir() / "prompts", "pi prompts"),
    ):
        if not link_dir.is_dir():
            continue
        broken = [p.name for p in link_dir.iterdir() if p.is_symlink() and not p.exists()]
        if broken:
            check("WARN", f"dangling links in {label}", ", ".join(sorted(broken)) + " (./setup.sh install removes ours)")
        else:
            check("PASS", f"no dangling links in {label}", "")

    width = max(len(label) for _, label, _ in results)
    failed = 0
    for status, label, detail in results:
        if status == "FAIL":
            failed += 1
        print(f"[{status}] {label.ljust(width)}  {detail}".rstrip())
    print(f"\n{len(results) - failed} checks passed or warned, {failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

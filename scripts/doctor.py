#!/usr/bin/env python3
"""Check that this machine can run leve-agentic-framework. Exit 1 if a required check fails.

Run it through ./setup.sh check. It only reads state: it never starts or stops anything.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import leveconfig  # noqa: E402

REPO = leveconfig.repo_dir()
results = []  # (status, label, detail) where status is PASS, WARN or FAIL


def check(status, label, detail=""):
    results.append((status, label, detail))


def pi_settings_path() -> Path:
    base = Path(os.environ.get("PI_CODING_AGENT_DIR", Path.home() / ".pi" / "agent"))
    return base / "settings.json"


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
    llama_bin = config["LEVE_LLAMA_BIN"]
    if shutil.which(llama_bin):
        check("PASS", "llama-server on PATH", shutil.which(llama_bin))
    else:
        check("FAIL", "llama-server on PATH", f"'{llama_bin}' not found (see README)")

    config_file = REPO / "config" / "leve.env"
    if config_file.is_file():
        check("PASS", "config/leve.env", "present")
    else:
        check("FAIL", "config/leve.env", "run ./setup.sh configure")

    models_dir = Path(config["LEVE_MODELS_DIR"])
    for role in ("LEVE_DEEP_MODEL", "LEVE_LIGHT_MODEL"):
        name = config[role]
        if not name:
            check("FAIL", role, "not set; run ./setup.sh configure")
        elif (models_dir / f"{name}.gguf").is_file():
            check("PASS", role, name)
        else:
            check("FAIL", role, f"{models_dir / (name + '.gguf')} not found")

    pi_pkgs = subprocess.run([pi, "list"], capture_output=True, text=True).stdout if pi else ""
    if "npm:pi-subagents" in pi_pkgs:
        check("PASS", "pi-subagents installed", "npm:pi-subagents")
    else:
        check("FAIL", "pi-subagents installed", "run ./setup.sh install")
    if str(REPO) in pi_pkgs:
        check("PASS", "this repository registered with Pi", str(REPO))
    else:
        check("FAIL", "this repository registered with Pi", "run ./setup.sh install")

    settings = {}
    try:
        settings = json.loads(pi_settings_path().read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        pass
    sub = settings.get("subagents", {})
    worker_model = sub.get("agentOverrides", {}).get("worker", {}).get("model")
    expected = leveconfig.model_id(config, config["LEVE_LIGHT_MODEL"]) if config["LEVE_LIGHT_MODEL"] else None
    if expected and worker_model == expected:
        check("PASS", "worker uses the light model", expected)
    elif expected:
        check("WARN", "worker uses the light model", f"found {worker_model!r}; run ./setup.sh install")
    guard_on = any(p.endswith("extensions/leve-guard/index.js") for p in sub.get("defaultSubagentOnlyExtensions", []))
    if guard_on:
        check("PASS", "guard extension reaches subagent children", "defaultSubagentOnlyExtensions")
    else:
        check("WARN", "guard extension reaches subagent children", "run ./setup.sh install")

    for link_dir, label in ((Path.home() / ".agents" / "skills", "~/.agents/skills"),
                            (Path(os.environ.get("PI_CODING_AGENT_DIR", Path.home() / ".pi" / "agent")) / "prompts", "pi prompts")):
        if not link_dir.is_dir():
            continue
        broken = [p.name for p in link_dir.iterdir() if p.is_symlink() and not p.exists()]
        if broken:
            check("WARN", f"dangling links in {label}", ", ".join(sorted(broken)) + " (./setup.sh install removes ours)")
        else:
            check("PASS", f"no dangling links in {label}", "")

    port = int(config["LEVE_PORT"])
    host = config["LEVE_HOST"]
    url = leveconfig.base_url(config) + "/health"
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:
            if resp.status == 200:
                check("PASS", "llama.cpp server", f"healthy at {host}:{port} (will be reused)")
            else:
                check("WARN", "llama.cpp server", f"HTTP {resp.status} at {url}")
    except OSError:
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex((host, port)) == 0:
                check("FAIL", "llama.cpp server", f"port {port} is used by something that is not a healthy llama.cpp")
            else:
                check("PASS", "llama.cpp server", f"not running; start-framework.command will start it on {host}:{port}")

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

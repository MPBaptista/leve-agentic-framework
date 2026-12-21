#!/usr/bin/env python3
"""Run golden tasks against a local model through Pi, and grade the result on the host.

For each task:
  1. a fresh temporary workspace is created (copied from the task's fixture, if any);
  2. Pi runs once in JSON mode with the model under test, in that workspace;
  3. the checks in the task are run against the workspace.

The model's own claim of success is never used. A task passes only when every check
passes, Pi exits cleanly, and the tool-call count is within the task's limit.

Outputs go to runs/<timestamp>-<model>/: results.json, and one <task>.events.jsonl
with the full Pi event stream for each task.

Examples:
  python3 evals/eval_runner.py --model llama.cpp/Ornith-1.5-9B-Q8_0
  python3 evals/eval_runner.py --model ollama/qwen2.5-coder:7b --only fix-bug-003
  python3 evals/eval_runner.py --model openai/gpt-5-mini
  python3 evals/eval_runner.py --list
  python3 -m unittest discover -s tests -p 'test_*.py'     # tests for this runner
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import leveconfig  # noqa: E402

TASKS_FILE = REPO / "evals" / "golden_tasks.json"
FIXTURES = REPO / "evals" / "fixtures"
GUARD = REPO / "extensions" / "leve-guard" / "index.js"
RUNS_DIR = REPO / "runs"

# Tools that would let the model delegate to other agents. Excluded so that a
# run measures one model on one task, not a delegation tree.
EXCLUDED_TOOLS = "subagent*,bg_wait*,subagents_enable"

EVAL_SYSTEM_PROMPT = (
    "You are running in an automated evaluation. The user has already approved this task, "
    "so complete it directly without asking for a plan approval. Check your work with a "
    "command before you finish, then reply with a short summary."
)

CHECK_REQUIRED = {
    "file_exists": ("path",),
    "dir_exists": ("path",),
    "file_contains": ("path", "text"),
    "unchanged": ("path",),
    "command": ("argv",),
}
COMMAND_TIMEOUT_S = 60


# ---------------------------------------------------------------- tasks

def load_tasks(path: Path) -> list:
    """Load and validate the task file. Raises ValueError with a precise message."""
    try:
        tasks = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if not isinstance(tasks, list) or not tasks:
        raise ValueError(f"{path}: expected a non-empty list of tasks")

    seen = set()
    for index, task in enumerate(tasks):
        where = f"{path.name} task #{index + 1}"
        for key in ("id", "prompt", "checks"):
            if key not in task:
                raise ValueError(f"{where}: missing '{key}'")
        if task["id"] in seen:
            raise ValueError(f"{where}: duplicate id '{task['id']}'")
        seen.add(task["id"])
        if not isinstance(task["checks"], list) or not task["checks"]:
            raise ValueError(f"{where} ({task['id']}): 'checks' must be a non-empty list")
        for check in task["checks"]:
            kind = check.get("type")
            if kind not in CHECK_REQUIRED:
                raise ValueError(f"{where} ({task['id']}): unknown check type {kind!r}")
            for field in CHECK_REQUIRED[kind]:
                if field not in check:
                    raise ValueError(f"{where} ({task['id']}): check '{kind}' needs '{field}'")
        if "max_tool_calls" in task and not (isinstance(task["max_tool_calls"], int) and task["max_tool_calls"] > 0):
            raise ValueError(f"{where} ({task['id']}): max_tool_calls must be a positive integer")
        if "fixture" in task and not (FIXTURES / task["fixture"]).is_dir():
            raise ValueError(f"{where} ({task['id']}): fixture '{task['fixture']}' not found under evals/fixtures")
    return tasks


def make_workspace(task: dict, parent: Path) -> Path:
    workspace = Path(tempfile.mkdtemp(prefix=f"leve-{task['id']}-", dir=parent))
    if "fixture" in task:
        shutil.copytree(FIXTURES / task["fixture"], workspace, dirs_exist_ok=True)
    return workspace


# ---------------------------------------------------------------- running Pi

def build_pi_command(pi: str, model: str, prompt: str, guard: bool, skill: str | None) -> list:
    cmd = [
        pi,
        "--mode", "json",
        "--no-session",
        "--model", model,
        # Measure the model on the task alone: no project instructions, skills or templates.
        "--no-context-files",
        "--no-skills",
        "--no-prompt-templates",
        "--exclude-tools", EXCLUDED_TOOLS,
        "--append-system-prompt", EVAL_SYSTEM_PROMPT,
    ]
    if guard:
        cmd += ["-e", str(GUARD)]
    if skill:
        cmd += ["--skill", skill]
    cmd += ["--", prompt]
    return cmd


def run_pi(cmd: list, cwd: Path, timeout: int) -> dict:
    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout
        )
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "timed_out": False,
            "seconds": round(time.monotonic() - started, 2),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "returncode": None,
            "stdout": exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
            "stderr": exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""),
            "timed_out": True,
            "seconds": round(time.monotonic() - started, 2),
        }


def parse_events(stdout: str) -> tuple:
    """Parse Pi's JSONL stream. Returns (events, number of lines that were not JSON)."""
    events, bad = [], 0
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except ValueError:
            bad += 1
    return events, bad


def summarize(events: list) -> dict:
    tool_calls = 0
    tool_errors = 0
    tool_names = {}
    output_tokens = 0
    input_tokens = 0
    final_text = ""
    settled = False
    for event in events:
        kind = event.get("type")
        if kind == "tool_execution_start":
            tool_calls += 1
            name = event.get("toolName", "?")
            tool_names[name] = tool_names.get(name, 0) + 1
        elif kind == "tool_execution_end" and event.get("isError"):
            tool_errors += 1
        elif kind == "message_end":
            message = event.get("message", {})
            if message.get("role") == "assistant":
                usage = message.get("usage") or {}
                output_tokens += int(usage.get("output", 0) or 0)
                input_tokens += int(usage.get("input", 0) or 0)
                text = "".join(
                    block.get("text", "") for block in message.get("content", []) if isinstance(block, dict)
                )
                if text.strip():
                    final_text = text.strip()
        elif kind == "agent_settled":
            settled = True
    return {
        "tool_calls": tool_calls,
        "tool_errors": tool_errors,
        "tool_names": tool_names,
        "output_tokens": output_tokens,
        "input_tokens": input_tokens,
        "final_text": final_text,
        "settled": settled,
    }


# ---------------------------------------------------------------- checks

def run_checks(checks: list, workspace: Path, fixture: str | None) -> list:
    """Grade the workspace. Every check is run, so the report shows all failures."""
    results = []
    for check in checks:
        kind = check["type"]
        try:
            ok, detail = _run_one(check, workspace, fixture)
        except (OSError, subprocess.SubprocessError) as exc:
            ok, detail = False, f"error: {exc}"
        results.append({"type": kind, "ok": ok, "detail": detail})
    return results


def _run_one(check: dict, workspace: Path, fixture: str | None) -> tuple:
    kind = check["type"]
    if kind in ("file_exists", "dir_exists", "file_contains", "unchanged"):
        target = (workspace / check["path"]).resolve()
        if workspace.resolve() not in target.parents and target != workspace.resolve():
            return False, "path escapes the workspace"

    if kind == "file_exists":
        ok = target.is_file()
        return ok, f"{check['path']} {'exists' if ok else 'is missing'}"

    if kind == "dir_exists":
        ok = target.is_dir()
        return ok, f"{check['path']} {'is a directory' if ok else 'is missing'}"

    if kind == "file_contains":
        if not target.is_file():
            return False, f"{check['path']} is missing"
        content = target.read_text(encoding="utf-8", errors="replace")
        ok = check["text"] in content
        return ok, f"{check['path']} {'contains' if ok else 'does not contain'} the expected text"

    if kind == "unchanged":
        if not fixture:
            return False, "'unchanged' needs a fixture to compare against"
        original = FIXTURES / fixture / check["path"]
        if not original.is_file():
            return False, f"{check['path']} is not in fixture '{fixture}'"
        if not target.is_file():
            return False, f"{check['path']} was deleted"
        ok = target.read_bytes() == original.read_bytes()
        return ok, f"{check['path']} {'is unchanged' if ok else 'was modified'}"

    if kind == "command":
        argv = check["argv"]
        if not (isinstance(argv, list) and all(isinstance(a, str) for a in argv)):
            return False, "argv must be a list of strings"
        proc = subprocess.run(
            argv, cwd=workspace, capture_output=True, text=True,
            stdin=subprocess.DEVNULL, timeout=COMMAND_TIMEOUT_S,
        )
        want_exit = check.get("expect_exit", 0)
        if proc.returncode != want_exit:
            return False, f"exit {proc.returncode}, expected {want_exit}"
        if "expect_stdout" in check and proc.stdout.strip() != check["expect_stdout"].strip():
            return False, f"stdout {proc.stdout.strip()!r}, expected {check['expect_stdout']!r}"
        return True, f"exit {proc.returncode}" + (", stdout matches" if "expect_stdout" in check else "")

    raise ValueError(f"unknown check type {kind!r}")  # unreachable after load_tasks


def grade(task: dict, run: dict, summary: dict, checks: list) -> bool:
    if run["timed_out"] or run["returncode"] != 0:
        return False
    if not all(c["ok"] for c in checks):
        return False
    limit = task.get("max_tool_calls")
    if limit is not None and summary["tool_calls"] > limit:
        return False
    return True


# ---------------------------------------------------------------- main

def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")


def run_task(task: dict, args, pi: str, model: str, scratch: Path, run_dir: Path) -> dict:
    workspace = make_workspace(task, scratch)
    try:
        cmd = build_pi_command(pi, model, task["prompt"], guard=not args.no_guard, skill=args.skill)
        run = run_pi(cmd, workspace, args.timeout)
        events, bad_lines = parse_events(run["stdout"])
        summary = summarize(events)
        checks = run_checks(task["checks"], workspace, task.get("fixture"))
        passed = grade(task, run, summary, checks)

        (run_dir / f"{slug(task['id'])}.events.jsonl").write_text(run["stdout"], encoding="utf-8")
        if run["stderr"].strip():
            (run_dir / f"{slug(task['id'])}.stderr.txt").write_text(run["stderr"], encoding="utf-8")

        if args.keep_workspaces:
            kept = run_dir / f"{slug(task['id'])}-workspace"
            shutil.copytree(workspace, kept, dirs_exist_ok=True)

        return {
            "id": task["id"],
            "passed": passed,
            "checks": checks,
            "timed_out": run["timed_out"],
            "exit_code": run["returncode"],
            "seconds": run["seconds"],
            "tool_calls": summary["tool_calls"],
            "tool_errors": summary["tool_errors"],
            "tool_names": summary["tool_names"],
            "output_tokens": summary["output_tokens"],
            "input_tokens": summary["input_tokens"],
            "unparsed_lines": bad_lines,
            "final_text": summary["final_text"][:2000],
        }
    finally:
        if not args.keep_workspaces:
            shutil.rmtree(workspace, ignore_errors=True)


def print_table(results: list) -> None:
    header = f"{'task':<14}{'result':<8}{'checks':<9}{'calls':<7}{'out tok':<9}{'seconds':<9}"
    print(header)
    print("-" * len(header))
    for r in results:
        done = sum(c["ok"] for c in r["checks"])
        checks_col = "%d/%d" % (done, len(r["checks"]))
        label = "PASS" if r["passed"] else ("TIMEOUT" if r["timed_out"] else "FAIL")
        print(f"{r['id']:<14}{label:<8}{checks_col:<9}{r['tool_calls']:<7}"
              f"{r['output_tokens']:<9}{r['seconds']:<9}")
    passed = sum(r["passed"] for r in results)
    print(f"\n{passed}/{len(results)} passed")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", help="Pi model reference, e.g. llama.cpp/<id>, ollama/<id>, or openai/<id>")
    parser.add_argument("--tasks", type=Path, default=TASKS_FILE, help="task file (default: evals/golden_tasks.json)")
    parser.add_argument("--only", help="comma-separated task ids to run")
    parser.add_argument("--timeout", type=int, default=900, help="seconds per task (default 900)")
    parser.add_argument("--pi", default=shutil.which("pi") or "pi", help="path to the pi binary")
    parser.add_argument("--skill", help="load this skill directory for the run, e.g. skills/orchestrator")
    parser.add_argument("--no-guard", action="store_true", help="do not load the leve-guard extension")
    parser.add_argument("--keep-workspaces", action="store_true", help="keep each task's workspace in the run folder")
    parser.add_argument("--list", action="store_true", help="validate and list the tasks, then exit")
    args = parser.parse_args(argv)

    try:
        tasks = load_tasks(args.tasks)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.only:
        wanted = {t.strip() for t in args.only.split(",") if t.strip()}
        unknown = wanted - {t["id"] for t in tasks}
        if unknown:
            print(f"error: unknown task ids: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2
        tasks = [t for t in tasks if t["id"] in wanted]

    if args.list:
        for t in tasks:
            print(f"{t['id']:<14} {len(t['checks'])} checks  {t.get('description', '')}")
        return 0

    if not args.model:
        print("error: --model is required (e.g. <provider>/<model-id>)", file=sys.stderr)
        return 2
    if not shutil.which(args.pi) and not Path(args.pi).is_file():
        print(f"error: pi not found ({args.pi}). Install Pi or pass --pi.", file=sys.stderr)
        return 2

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = RUNS_DIR / f"{stamp}-{slug(args.model)}"
    run_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="leve-evals-"))
    print(f"model: {args.model}\nrun folder: {run_dir}\n")

    results = []
    try:
        for task in tasks:
            print(f"running {task['id']} ...", flush=True)
            try:
                result = run_task(task, args, args.pi, args.model, scratch, run_dir)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                result = {"id": task["id"], "passed": False, "checks": [], "timed_out": False,
                          "exit_code": None, "seconds": 0, "tool_calls": 0, "tool_errors": 0,
                          "tool_names": {}, "output_tokens": 0, "input_tokens": 0,
                          "unparsed_lines": 0, "final_text": "", "error": str(exc)}
            results.append(result)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    (run_dir / "results.json").write_text(
        json.dumps({"model": args.model, "guard": not args.no_guard, "skill": args.skill,
                    "results": results}, indent=2) + "\n",
        encoding="utf-8",
    )
    print()
    print_table(results)
    print(f"\nresults: {run_dir / 'results.json'}")
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())

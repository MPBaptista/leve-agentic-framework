# leve-agentic-framework

Run coding agents through [Pi](https://pi.dev) with an orchestrator workflow, role-based subagents, deterministic guardrails, evals, and scripts to set it up on a new machine.

The framework is tied to **Pi only**. Pi handles model providers, endpoints and model discovery, so you can change the inference engine behind Pi (Splash-M1, llama.cpp, vLLM, Ollama, ...) without changing LEVE. Configure your models in Pi as usual; LEVE just uses Pi's model references.

Status: tested on macOS (Apple Silicon, 32 GB) with Pi 1.8.0 (earlier versions tested with 1.5.2). Linux should work for everything except the double-clickable `.command` launcher; the scripts avoid macOS-only flags, but this has not been run on Linux.

## How models are chosen

- **Deep / main session model:** not pinned by LEVE. Choose it per session in Pi; the main session, `reviewer` and `oracle` all use it (`inherit`).
- **Light model:** optional, for `scout` and `worker`. Set it in `config/leve.env` as a Pi model reference (`provider/model`, for example `splash/local/qwen4`). Leave it empty and every role inherits the session model.
- **Per-tier providers / cloud setup:** not needed. Configure providers in Pi's own configuration; LEVE does not store endpoints, API keys or backend types.

## Requirements

| Component | Tested with | Why |
|---|---|---|
| [Pi](https://pi.dev) (`pi` on PATH) | 1.8.0 (1.5.2 earlier) | The agent harness and model client. |
| [pi-subagents](https://www.npmjs.com/package/pi-subagents) | 0.90.0 | Subagent roles (`scout`, `worker`, `reviewer`, `oracle`). Installed by `./setup.sh install`. |
| Python | 3.9 or newer | Setup helpers and evals. Standard library only. |
| Node.js | 20 or newer | Guard extension and its tests. Standard library only. Pi 1.8 itself needs Node 22.19+. |
| Local model server | any engine Pi can reach | Splash-M1, llama.cpp, Ollama, vLLM, ... managed by you or by Pi. LEVE does not start it. |

## Quick start

```bash
git clone <this repository> leve-agentic-framework
cd leve-agentic-framework

# Configure your model provider in Pi as you normally do, then:
./setup.sh configure --light splash/local/qwen4   # optional; omit or leave empty to inherit
./setup.sh install                                # registers repo with Pi and merges role settings
./setup.sh check                                  # every line should be PASS or an expected WARN
```

Start Pi in a project, choose the main model for the session, and work. `start-framework.command` is an optional double-clickable launcher that opens Pi in `LEVE_WORKSPACE` (default: your home folder); it does not start any inference server.

`./setup.sh configure` flags:

```bash
./setup.sh configure [--light <provider/model>] [--concurrency N] [--timeout-ms MS] [--workspace DIR]
```

It updates only LEVE's keys in `config/leve.env` and removes obsolete backend fields from older versions.

## Using it

### Orchestrated work in a project

```bash
./setup.sh project ~/path/to/your/project   # adds a policy block to its AGENTS.md
```

Then start Pi in that project and ask for a change. The orchestrator answers questions directly, and for changes it writes a plan to `.leve/STATE.md` and shows it. The guard keeps file changes and mutating shell commands blocked until you run `/leve-approve`; `/leve-revoke` closes the gate again. After approval the orchestrator runs the steps, checks each one with a command, and reports what it verified. Fill in the test and build commands in the project's `AGENTS.md`.

### Prompt templates

| Command | Purpose |
|---|---|
| `/go <goal>` | Hand a goal to the orchestrator (plan first, then approval). |
| `/dev-mode <task>` | Plan-act-verify cycle for a complex task. |
| `/refactor <target>` | Refactor with a behaviour-first checklist. |

### Workflow script

`workflows/fix-and-test.js` runs a worker until a host-run check passes, with at most two retries:

```text
subagent({ workflow: "./workflows/fix-and-test.js",
           args: { task: "Fix the failing add() in calc.py", gate: "python3 -m unittest -q" } })
```

Validate it before running with `subagent({ action: "validate", workflow: "./workflows/fix-and-test.js" })`.

## Guardrails

Three layers, each enforced by code rather than by the prompt:

1. **Tool allowlists per role.** `scout`, `reviewer` and `oracle` cannot edit files or run commands. Only `worker` can. Set in Pi settings by `./setup.sh install`.
2. **The `leve-guard` extension.** Every tool call is judged before it runs: destructive shell commands, bulk deletes (including `find -exec rm` and interpreter one-liners), writes outside the workspace, writes and shell redirects to `.git`, secrets or the approval marker, and reads of secret files (including through symlinks). Piping a download into a shell is blocked. Network tools (`curl`, `git clone`, ...) are allowed because installs and remote services need them. Every decision goes to `.leve/trace.jsonl`. There is no tool-call budget or hard stop by call count.
3. **Host-run gates.** A step counts as done when its check command exits 0 on the host, not when the model says so.

The plan gate is enforced by the guard: in a project that opted in, file changes and shell commands other than a read-only allowlist are blocked until you run `/leve-approve`. The guard is a set of rules and a gate, not a security boundary: a model trying hard enough can find a route around them, and a targeted delete of a named file is not blocked. For real isolation, run Pi in a container or VM (Pi's own guidance is in the `docs/security.md` file of the installed package). Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#guardrails).

## Evals

```bash
python3 evals/eval_runner.py --list
python3 evals/eval_runner.py --model splash/local/qwen4               # full suite, any Pi model reference
python3 evals/eval_runner.py --model splash/local/qwen4 --only fix-bug-003
```

Each task runs in a fresh temporary workspace through Pi's JSON mode, and the host grades the workspace. A run writes `runs/<timestamp>-<model>/results.json` and the full event stream per task, and passes the model reference through to Pi unchanged. Tasks and their checks are in `evals/golden_tasks.json`; fixtures are in `evals/fixtures/`. Results from our runs are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#evals).

## Tests

```bash
npm test
```

This runs `node --test tests/guard.test.mjs` (guard rules) and `python3 -m unittest discover -s tests -p 'test_*.py'` (eval runner, configuration merge, policy block).

## Files

| Path | What it is |
|---|---|
| `setup.sh` | `configure`, `check`, `install`, `uninstall`, `project` |
| `start-framework.command` | Optional launcher: opens Pi in `LEVE_WORKSPACE` |
| `scripts/configure_leve.py` | Writes/updates `config/leve.env` (light model, limits, workspace) |
| `scripts/configure_pi.py` | Merges per-role models/tools, guard extension, and limits into Pi config, with backups |
| `scripts/doctor.py` | The checks behind `./setup.sh check` |
| `scripts/project_policy.py` | Adds or refreshes the policy block in a project's `AGENTS.md` |
| `extensions/leve-guard/` | The guard extension |
| `skills/orchestrator/` | Workflow rules: triage, plan and approval, delegation, verification, recovery, state |
| `skills/` (others) | `software-engineer`, `test-engineer`, `doc-architect`, `security-auditor` |
| `prompts/` | Prompt templates (`/go`, `/dev-mode`, `/refactor`) |
| `workflows/fix-and-test.js` | Worker-until-the-gate-passes workflow |
| `templates/AGENTS.project.md` | The policy block that `./setup.sh project` installs |
| `evals/` | Golden tasks, fixtures and the runner |
| `config/leve.env.example` | Every setting, with comments. Your copy is `config/leve.env` (git-ignored) |
| `docs/ARCHITECTURE.md` | Design decisions, evidence, and the rationale behind each choice |

## Configuration

All settings live in `config/leve.env` (see `config/leve.env.example`). Environment variables with the same name override the file.

| Variable | Default | Meaning |
|---|---|---|
| `LEVE_LIGHT_MODEL` | empty | Pi model reference (`provider/model`) for `scout` and `worker`; empty = inherit the session model |
| `LEVE_SUBAGENT_CONCURRENCY` | `1` | Max concurrent subagent children (`1` = sequential) |
| `LEVE_SUBAGENT_TIMEOUT_MS` | `900000` | Subagent run timeout |
| `LEVE_WORKSPACE` | `$HOME` | Folder Pi opens in when launched from `start-framework.command` |

Pi's own `settings.json` and `models.json` hold providers, endpoints, API keys, and the default/session model. LEVE's installer does not overwrite the default model.

## Troubleshooting

- **Wrong model is used for scout/worker.** Set `LEVE_LIGHT_MODEL` in `config/leve.env` to the Pi reference (for example `splash/local/qwen4`), run `./setup.sh install`, then `/reload` in Pi.
- **Main session model changes or roles disagree.** Reviewer and oracle inherit the session model, so change it with Pi's model selector in the session. LEVE never pins `defaultModel`.
- **Subagents do not follow the new settings.** Run `./setup.sh install` again, then `/reload` in Pi. Settings for pi-subagents live in Pi's `settings.json` (`subagents.*`) and `extensions/subagent/config.json`. A file named `subagents.json` is not read.
- **A command is blocked unexpectedly.** Read `.leve/trace.jsonl` in the project for the rule that fired. Adjust the command, or change the policy in `extensions/leve-guard/index.js` and add a test.
- **Eval runner cannot find the model.** Use the exact Pi reference shown by Pi's model list, e.g. `provider/model`.

## Uninstall

```bash
./setup.sh uninstall   # removes this repo from Pi; other settings and pi-subagents are left alone
```

## License

MIT. See [LICENSE](LICENSE).

# leve-agentic-framework

Run coding agents on local llama.cpp models through [Pi](https://pi.dev). The framework adds an orchestrator workflow, role-based subagents, deterministic guardrails, evals, and scripts to set everything up on a new machine.

Status: tested on macOS (Apple Silicon, 32 GB) with the versions below. Linux should work for everything except the launcher, which is macOS-specific; the scripts avoid macOS-only flags, but this has not been run on Linux.

## Requirements

| Component | Tested with | Why |
|---|---|---|
| [Pi](https://pi.dev) (`pi` on PATH) | 1.5.2 | The agent harness. Install from the official package or `npm`. |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) (`llama-server` on PATH) | build 12359 (`b1b770d90`) | Serves the local models in router mode. Install with `brew install llama.cpp` on macOS. |
| [pi-subagents](https://www.npmjs.com/package/pi-subagents) | 0.90.0 | Subagent roles (`scout`, `worker`, `reviewer`, `oracle`). Installed by `./setup.sh install`. |
| Python | 3.9 or newer | Setup helpers and evals. Standard library only. |
| Node.js | 20 or newer | Guard extension and its tests. Standard library only. |
| GGUF models | any two instruct models | One deep (planner) and one light (worker). Tested: `gemma-4-26B-A4B-it-UD-Q4_K_XL` (deep) and `Ornith-1.5-9B-Q8_0` (light). |

Hardware note: on a 32 GB machine the two models above **cannot be loaded at the same time**. The deep model returns `500 Compute error` on every request while the light model is resident. The framework therefore loads one model at a time by default (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#model-loading)).

## Quick start

```bash
git clone <this repository> leve-agentic-framework
cd leve-agentic-framework

./setup.sh configure      # pick your models and port; writes config/leve.env (git-ignored)
./setup.sh install        # registers this repo with Pi, installs pi-subagents, merges Pi settings
./setup.sh check          # every line should be PASS or an expected WARN

./start-framework.command # starts llama.cpp (or reuses it) and opens Pi
```

`./setup.sh configure` also accepts flags, for scripted installs:

```bash
./setup.sh configure --models-dir ~/models --deep <deep-model-id> --light <light-model-id> --port 8080
```

Model ids are the GGUF file names without `.gguf`. Only files directly in the models directory are discovered.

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
2. **The `leve-guard` extension.** Every tool call is judged before it runs: destructive shell commands, bulk deletes (including `find -exec rm` and interpreter one-liners), network tools (off unless `LEVE_ALLOW_NETWORK=1`), writes outside the workspace, writes to `.git` or secrets, and reads of secret files. Every decision goes to `.leve/trace.jsonl`. It also caps the tool calls per session (`LEVE_MAX_TOOL_CALLS`, default 200).
3. **Host-run gates.** A step counts as done when its check command exits 0 on the host, not when the model says so.

The guard is a denylist. It stops accidents and makes policy visible, but it is not a security boundary, and a targeted delete of a named file is not blocked. For real isolation, run Pi in a container or VM (Pi's own guidance is in the `docs/security.md` file of the installed package). Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#guardrails).

## Evals

```bash
python3 evals/eval_runner.py --list
python3 evals/eval_runner.py --model llama.cpp/<model-id>               # full suite
python3 evals/eval_runner.py --model llama.cpp/<model-id> --only fix-bug-003
```

Each task runs in a fresh temporary workspace through Pi's JSON mode, and the host grades the workspace. A run writes `runs/<timestamp>-<model>/results.json` and the full event stream per task. Tasks and their checks are in `evals/golden_tasks.json`; fixtures are in `evals/fixtures/`. Results from our runs are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#evals).

## Tests

```bash
npm test
```

This runs `node --test tests/guard.test.mjs` (guard rules) and `python3 -m unittest discover -s tests -p 'test_*.py'` (eval runner, configuration merge, policy block).

## Files

| Path | What it is |
|---|---|
| `setup.sh` | `configure`, `check`, `install`, `uninstall`, `project` |
| `start-framework.command` | Double-clickable launcher: starts or reuses llama.cpp, opens Pi, stops only what it started |
| `scripts/start-llama.sh` | Starts the llama.cpp router, reuses a healthy one, never kills other processes |
| `scripts/configure_pi.py` | Merges the per-role settings into Pi's config, with backups |
| `scripts/doctor.py` | The checks behind `./setup.sh check` |
| `scripts/project_policy.py` | Adds or refreshes the policy block in a project's `AGENTS.md` |
| `extensions/leve-guard/` | The guard extension |
| `skills/orchestrator/` | Workflow rules: triage, plan and approval, delegation, verification, recovery, state |
| `skills/` (others) | `software-engineer`, `test-engineer`, `doc-architect` |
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
| `LEVE_MODELS_DIR` | `~/models` | Directory with GGUF files |
| `LEVE_DEEP_MODEL` / `LEVE_LIGHT_MODEL` | (set by `configure`) | Model ids for planning and for workers |
| `LEVE_PORT` / `LEVE_HOST` | `8080` / `127.0.0.1` | llama.cpp router address |
| `LEVE_MAX_LOADED_MODELS` | `1` | Models resident at once. Keep `1` on 32 GB machines |
| `LEVE_CONTEXT` | `32768` | Context window in tokens |
| `LEVE_WORKSPACE` | `$HOME` | Folder Pi opens in when launched from `start-framework.command` |
| `LEVE_MAX_TOOL_CALLS` | `200` | Guard budget per session |
| `LEVE_ALLOW_NETWORK` | `0` | Set to `1` to let the agent use network tools |

## Troubleshooting

- **`./setup.sh check` reports the server as "not a healthy llama.cpp".** Something else is on the port. Stop it, or change `LEVE_PORT`. The framework never kills processes it did not start.
- **The deep model returns `500 Compute error`.** Two models are loaded at once. Restart the router with `LEVE_MAX_LOADED_MODELS=1`, or unload one.
- **Subagents do not follow the new settings.** Run `./setup.sh install` again, then `/reload` in Pi. Settings for pi-subagents live in Pi's `settings.json` (`subagents.*`) and `extensions/subagent/config.json`. A file named `subagents.json` is not read.
- **A command is blocked unexpectedly.** Read `.leve/trace.jsonl` in the project for the rule that fired. Adjust the command, or change the policy in `extensions/leve-guard/index.js` and add a test.

## Uninstall

```bash
./setup.sh uninstall   # removes this repo from Pi; other settings and pi-subagents are left alone
```

## License

MIT. See [LICENSE](LICENSE).

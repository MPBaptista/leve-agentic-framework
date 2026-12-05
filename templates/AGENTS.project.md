## leve-agentic-framework

This project uses the leve orchestrator for work that changes files or runs commands. The workflow rules live in the `orchestrator` skill; this block holds only project facts.

- Questions and explanations: answer directly, without a plan.
- Changes: use the `orchestrator` skill. Plan, wait for approval, then execute and check each step.
- Approval: the user runs `/leve-approve` after reading the plan. Until then, file changes and mutating shell commands are blocked by the guard. `/leve-revoke` closes the gate again.
- State: keep `.leve/STATE.md` current, and re-read it after context compaction.
- Network access is blocked by the guard by default. Enable it for one session with `LEVE_ALLOW_NETWORK=1` only when the approved plan needs it.

### Verification commands

Fill these in for this project. The orchestrator runs them to check each step.

- Tests: `<command>`
- Build or lint: `<command>`

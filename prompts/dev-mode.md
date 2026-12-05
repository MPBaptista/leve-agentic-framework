---
description: Enforces a Plan-Act-Verify cycle for complex tasks.
argument-hint: "<task>"
---
# Plan-Act-Verify mode

Task: $@

Follow this cycle, one step at a time:

1. **PLAN**: write the steps, and for each step the command that proves it is done.
2. **ACT**: do the first step.
3. **VERIFY**: run that command and report its output.
4. **REPEAT**: move to the next step only after the check passes.

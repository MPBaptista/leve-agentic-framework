---
description: Refactor code for readability and maintainability without changing behaviour.
argument-hint: "<file or description>"
---
Refactor: $@

Principles:
- **Behaviour first**: the observable behaviour must not change. Run the tests before and after.
- **Remove duplication** where the duplicates are the same concept, not just similar text.
- **Clear names** that describe what the code does.
- **One responsibility** per function or class.
- **Lower complexity**: flatten nested conditionals and return early.

Keep the diff focused. At the end, report the verification command and its result.

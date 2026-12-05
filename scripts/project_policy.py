#!/usr/bin/env python3
"""Add or refresh the LEVE policy block in a project's AGENTS.md.

Pi loads AGENTS.md from the working directory and its parents on every start.
The block sits between two marker lines, so the file can hold the project's own
instructions too, and running this again replaces the block instead of adding
a second copy.

Usage: project_policy.py TARGET_AGENTS_MD TEMPLATE
"""

import sys
from pathlib import Path

BEGIN = "<!-- leve:begin (managed by leve-agentic-framework; edit outside this block) -->"
END = "<!-- leve:end -->"


def render(template: str) -> str:
    return f"{BEGIN}\n{template.strip()}\n{END}\n"


def apply(existing: str, template: str) -> str:
    block = render(template)
    if BEGIN in existing and END in existing:
        head, _, rest = existing.partition(BEGIN)
        _, _, tail = rest.partition(END)
        tail = tail.lstrip("\n")
        return head + block + ("\n" + tail if tail else "")
    if existing.strip():
        return existing.rstrip("\n") + "\n\n" + block
    return block


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    target, template_path = Path(argv[1]), Path(argv[2])
    template = template_path.read_text(encoding="utf-8")
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    updated = apply(existing, template)
    if updated == existing:
        print(f"{target}: already up to date")
        return 0
    target.write_text(updated, encoding="utf-8")
    print(f"{target}: policy block {'updated' if BEGIN in existing else 'added'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

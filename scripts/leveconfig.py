"""Read the LEVE configuration: config/leve.env first, then environment overrides.

The file uses plain KEY=VALUE lines (no shell expansion). Environment variables
with the same name win, so one-off runs can override the file.

Pi owns providers, endpoints and model discovery. LEVE only stores the optional
light model used by the scout/worker roles, plus subagent limits and workspace.
The main session model (and therefore the reviewer and oracle roles) is
whatever model the user selects for the session in Pi.
"""

import os
from pathlib import Path

DEFAULTS = {
    # Full Pi model reference for the light roles (scout, worker), e.g.
    # splash/local/qwen4. Empty means every role inherits the session model.
    "LEVE_LIGHT_MODEL": "",
    "LEVE_SUBAGENT_CONCURRENCY": "1",
    "LEVE_SUBAGENT_TIMEOUT_MS": "900000",
    "LEVE_WORKSPACE": "",
}


def repo_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def parse_env_file(path: Path) -> dict:
    values = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def load(root: Path | None = None) -> dict:
    root = root or repo_dir()
    config = dict(DEFAULTS)
    config.update(parse_env_file(root / "config" / "leve.env"))
    for key in list(config):
        if key in os.environ:
            config[key] = os.environ[key]
    return config


def light_model(config: dict) -> str:
    """Pi model reference for the light roles, or empty to inherit the session model."""
    return (config.get("LEVE_LIGHT_MODEL") or "").strip()

"""Read the LEVE configuration: config/leve.env first, then environment overrides.

The file uses plain KEY=VALUE lines (no shell expansion). Environment variables
with the same name win, so one-off runs can override the file.
"""

import os
from pathlib import Path

DEFAULTS = {
    "LEVE_PROVIDER": "llama.cpp",
    "LEVE_HOST": "127.0.0.1",
    "LEVE_PORT": "8080",
    "LEVE_MODELS_DIR": "~/models",
    "LEVE_DEEP_MODEL": "",
    "LEVE_LIGHT_MODEL": "",
    "LEVE_MAX_LOADED_MODELS": "1",
    "LEVE_CONTEXT": "32768",
    "LEVE_LLAMA_BIN": "llama-server",
    "LEVE_LOG_DIR": "logs",
    "LEVE_START_TIMEOUT": "120",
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
    for key in DEFAULTS:
        if key in os.environ:
            config[key] = os.environ[key]
    config["LEVE_MODELS_DIR"] = os.path.expanduser(config["LEVE_MODELS_DIR"])
    return config


def model_id(config: dict, name: str) -> str:
    """Pi model reference for a local model, e.g. llama.cpp/Ornith-1.5-9B-Q8_0."""
    return f"{config['LEVE_PROVIDER']}/{name}"


def base_url(config: dict) -> str:
    return f"http://{config['LEVE_HOST']}:{config['LEVE_PORT']}"

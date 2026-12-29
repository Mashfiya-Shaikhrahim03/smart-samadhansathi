"""Unified secrets loader for FastAPI & standalone scripts (env vars or .streamlit/secrets.toml)."""
import os
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SECRETS_FILE = ROOT / ".streamlit" / "secrets.toml"
_CACHE: dict | None = None


def _load_toml() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    if SECRETS_FILE.is_file():
        try:
            _CACHE = tomllib.loads(SECRETS_FILE.read_text(encoding="utf-8"))
        except Exception:
            _CACHE = {}
    else:
        _CACHE = {}
    return _CACHE


def get_secret(name: str, default=None):
    env_val = os.getenv(name)
    if env_val is not None and env_val != "":
        return env_val
    return _load_toml().get(name, default)


def has_secret(name: str) -> bool:
    val = get_secret(name)
    return bool(val)

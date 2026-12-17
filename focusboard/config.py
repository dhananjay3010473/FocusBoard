"""Configuration constants and runtime settings for FocusBoard."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
DEFAULT_DB_PATH = BASE_DIR / "data" / "focusboard.db"

VALID_STATUSES = ("todo", "in_progress", "done")
VALID_PRIORITIES = ("low", "medium", "high")
TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60
MAX_REQUEST_BODY_BYTES = 1_048_576


@dataclass(frozen=True)
class Settings:
    """Runtime server configuration."""

    host: str
    port: int
    db_path: Path
    secret_key: str
    static_dir: Path = STATIC_DIR


def load_settings() -> Settings:
    """Build Settings from environment variables with safe local defaults."""
    db_env = os.environ.get("FOCUSBOARD_DB_PATH")
    db_path = Path(db_env) if db_env else DEFAULT_DB_PATH
    secret = os.environ.get("FOCUSBOARD_SECRET") or secrets.token_hex(32)
    host = os.environ.get("FOCUSBOARD_HOST", "127.0.0.1")
    port = int(os.environ.get("FOCUSBOARD_PORT", "8000"))
    return Settings(
        host=host,
        port=port,
        db_path=db_path,
        secret_key=secret,
    )

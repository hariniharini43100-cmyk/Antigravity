"""Central configuration for IntraSocial."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("INTRASOCIAL_DATA_DIR", str(BASE_DIR / "data")))
SECRET_FILE = DATA_DIR / ".jwt_secret"


def _load_or_create_secret() -> str:
    env_secret = os.getenv("INTRASOCIAL_SECRET")
    if env_secret:
        return env_secret
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        stored = SECRET_FILE.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(generated, encoding="utf-8")
    return generated


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    app_name: str = "IntraSocial"
    api_host: str = os.getenv("INTRASOCIAL_API_HOST", "0.0.0.0")
    api_port: int = int(os.getenv("INTRASOCIAL_API_PORT", "8000"))
    ui_host: str = os.getenv("INTRASOCIAL_UI_HOST", "0.0.0.0")
    ui_port: int = int(os.getenv("INTRASOCIAL_UI_PORT", "8501"))
    api_base_url: str = os.getenv("INTRASOCIAL_API_URL", "http://127.0.0.1:8000")
    db_path: Path = Path(os.getenv("INTRASOCIAL_DB_PATH", str(DATA_DIR / "intrasocial.db")))
    jwt_secret: str = _load_or_create_secret()
    token_ttl_seconds: int = int(os.getenv("INTRASOCIAL_TOKEN_TTL", "43200"))
    feed_page_size: int = int(os.getenv("INTRASOCIAL_FEED_PAGE_SIZE", "10"))


settings = Settings()

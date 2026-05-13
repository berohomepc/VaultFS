import logging
from pathlib import Path

from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)

_WEAK_JWT_SECRETS = {
    "change-me-in-production",
    "change-me-to-a-random-string",
    "",
}


class Settings(BaseSettings):
    storage_path: str = "./data/storage"
    db_path: str = "./data/index.db"

    # No default — server refuses to start if unset in .env
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_access_expire_minutes: int = 60
    jwt_refresh_expire_days: int = 30

    # Allowed CORS origins (comma-separated in .env or a JSON list)
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:4173"]

    # Max file size to index for full-text search (10 MB)
    fts_max_file_bytes: int = 10 * 1024 * 1024

    # Max single-file upload size (500 MB)
    max_upload_bytes: int = 500 * 1024 * 1024

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()

# ── startup guards ────────────────────────────────────────────────────────────

if settings.jwt_secret in _WEAK_JWT_SECRETS:
    raise RuntimeError(
        "JWT_SECRET is not set or uses a known weak default. "
        "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
    )

Path(settings.storage_path).mkdir(parents=True, exist_ok=True)
Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)

"""DB connection helpers.

Схема БД управляется через Alembic (см. backend/migrations/). На старте
приложения main.py выполняет `alembic upgrade head` — никаких CREATE TABLE
или ALTER здесь больше нет.
"""

from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite
from alembic import command
from alembic.config import Config

from config import settings

_BACKEND_DIR = Path(__file__).resolve().parent


def run_migrations() -> None:
    """Apply pending Alembic revisions. Synchronous — call once at startup."""
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "migrations"))
    cfg.set_main_option(
        "sqlalchemy.url",
        f"sqlite:///{Path(settings.db_path).resolve()}",
    )
    command.upgrade(cfg, "head")


@asynccontextmanager
async def open_db():
    """Async context manager for use outside FastAPI's dependency system (e.g. lifespan)."""
    db = await aiosqlite.connect(settings.db_path)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
    finally:
        await db.close()


async def get_db():
    """FastAPI generator dependency — connection is automatically closed after each request."""
    async with open_db() as db:
        yield db

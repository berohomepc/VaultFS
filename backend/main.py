import importlib
import pkgutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

import extensions as ext_pkg
from acl import router as acl_router
from audit import router as audit_router
from auth import router as auth_router, seed_admin
from public_links import router as links_router, anonymous_router as p_router
from config import settings
from database import get_db, open_db, run_migrations
from extensions import ExtensionRegistry
from indexer import start as start_indexer
from limiter import limiter
from shares import router as shares_router
from storage import router as storage_router

BASE_DIR    = Path(__file__).parent.parent
STORAGE     = Path(settings.storage_path).resolve()
USERS_ROOT  = STORAGE / "users"
SHARES_ROOT = STORAGE / "shares"


def _ensure_storage_layout() -> None:
    USERS_ROOT.mkdir(parents=True, exist_ok=True)
    SHARES_ROOT.mkdir(parents=True, exist_ok=True)


def _load_extensions() -> None:
    for mod in pkgutil.iter_modules(ext_pkg.__path__, ext_pkg.__name__ + "."):
        importlib.import_module(mod.name)


@asynccontextmanager
async def lifespan(app: FastAPI):
    run_migrations()
    _ensure_storage_layout()

    async with open_db() as db:
        await seed_admin(db)

    _load_extensions()
    for ext in ExtensionRegistry.all():
        app.include_router(ext.router)

    # Mount static files AFTER all API/extension routes so it doesn't shadow them (L-7)
    frontend_dist = BASE_DIR / "frontend" / "dist"
    if frontend_dist.exists():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    start_indexer(run_full_scan=True)
    yield


app = FastAPI(title="VaultFS", lifespan=lifespan)

# Rate limiting (C-4)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS — origins from config (M-1)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth_router)
app.include_router(storage_router)
app.include_router(shares_router)
app.include_router(acl_router)
app.include_router(audit_router)
app.include_router(links_router)
app.include_router(p_router)


@app.get("/api/extensions")
async def list_extensions():
    return ExtensionRegistry.manifest()

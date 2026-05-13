"""Storage layout constants and path-resolution helpers shared by storage.py,
permissions.py, public_links.py and extensions."""

from pathlib import Path

from fastapi import HTTPException

from config import settings

STORAGE     = Path(settings.storage_path).resolve()
USERS_ROOT  = STORAGE / "users"
SHARES_ROOT = STORAGE / "shares"
TRASH_ROOT  = STORAGE / ".trash"
VERSIONS_ROOT = STORAGE / ".versions"


def safe_path(rel: str, root: Path) -> Path:
    """Resolve `root / rel` and reject path traversal."""
    root = root.resolve()
    target = (root / rel.lstrip("/")).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(400, "Path traversal detected")
    return target

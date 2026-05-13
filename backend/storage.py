import asyncio
import hashlib
import html
import mimetypes
import os
import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from typing import AsyncIterator
from urllib.parse import quote

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import audit
from auth import UserCtx, _system_guard, require_auth
from config import settings
from database import get_db
from indexer import schedule_index
from paths import SHARES_ROOT, STORAGE, TRASH_ROOT, USERS_ROOT, VERSIONS_ROOT, safe_path
from permissions import Perm, Space, check, require, resolve_space

router = APIRouter(
    prefix="/api/files",
    tags=["files"],
    dependencies=[Depends(require_auth)],
)

CHUNK = 256 * 1024


# ── helpers ───────────────────────────────────────────────────────────────────

async def _stream_file(path: Path) -> AsyncIterator[bytes]:
    async with aiofiles.open(path, "rb") as f:
        while chunk := await f.read(CHUNK):
            yield chunk


def _fts_escape(q: str) -> str:
    """Wrap query in double quotes for FTS5 phrase search."""
    return '"' + q.replace('"', '""') + '"'


def _parent_path(rel: str) -> str:
    rel = rel.strip("/").replace("\\", "/")
    idx = rel.rfind("/")
    return rel[:idx] if idx != -1 else ""


# ── content-sniffing for upload security ──────────────────────────────────────

# Extensions that almost always carry executable content
_BLOCKED_EXTENSIONS = {
    ".exe", ".dll", ".com", ".bat", ".cmd", ".ps1", ".vbs", ".scr",
    ".pif", ".msi", ".jar", ".app", ".dmg", ".sh", ".bash",
}

# Magic-byte signatures for executable file formats. Each tuple is (label, prefix).
_MAGIC_EXECUTABLES = [
    ("PE executable (.exe/.dll)",   b"MZ"),
    ("ELF executable",              b"\x7fELF"),
    ("Mach-O 32 BE",                b"\xfe\xed\xfa\xce"),
    ("Mach-O 64 BE",                b"\xfe\xed\xfa\xcf"),
    ("Mach-O 32 LE",                b"\xce\xfa\xed\xfe"),
    ("Mach-O 64 LE",                b"\xcf\xfa\xed\xfe"),
    ("Universal binary",            b"\xca\xfe\xba\xbe"),
    ("Shell script (shebang)",      b"#!"),
]


def _sniff_blocked(blob: bytes, filename: str) -> str | None:
    """Return a description if `blob`/`filename` looks like a blocked executable."""
    ext = Path(filename).suffix.lower()
    if ext in _BLOCKED_EXTENSIONS:
        return f"blocked extension '{ext}'"
    for label, sig in _MAGIC_EXECUTABLES:
        if blob.startswith(sig):
            return label
    return None


# ── version helpers ──────────────────────────────────────────────────────────

async def _get_versions_keep(db) -> int:
    async with db.execute(
        "SELECT value FROM config WHERE key = 'versions_keep'"
    ) as cur:
        row = await cur.fetchone()
    try:
        return int(row["value"]) if row else 5
    except Exception:
        return 5


def _space_key(space: Space) -> tuple[str, int | None, int]:
    """Identity tuple for grouping versions per space."""
    if space.kind == "share":
        return ("share", space.share_id, space.owner_user_id)
    return ("personal", None, space.owner_user_id)


async def _save_version(db, space: Space, target: Path, rel_path: str, user: UserCtx) -> int:
    """Move `target` into .versions/<id> and record metadata. Returns version id."""
    VERSIONS_ROOT.mkdir(parents=True, exist_ok=True)
    size = target.stat().st_size
    mime, _ = mimetypes.guess_type(target.name)
    scope, share_id, owner_id = _space_key(space)

    cur = await db.execute(
        """
        INSERT INTO file_versions(scope, share_id, space_owner_id, rel_path,
                                  version_path, size, mime_type, created_by)
        VALUES(?,?,?,?,?,?,?,?)
        """,
        (scope, share_id, owner_id, rel_path, "", size, mime, user.id),
    )
    version_id = cur.lastrowid
    await db.commit()

    dest = VERSIONS_ROOT / str(version_id)
    shutil.move(str(target), str(dest))
    await db.execute(
        "UPDATE file_versions SET version_path = ? WHERE id = ?",
        (str(dest), version_id),
    )
    await db.commit()

    # Trim old versions beyond retention
    keep = await _get_versions_keep(db)
    async with db.execute(
        """
        SELECT id, version_path FROM file_versions
        WHERE scope = ? AND share_id IS ? AND space_owner_id = ? AND rel_path = ?
        ORDER BY created_at DESC
        """,
        (scope, share_id, owner_id, rel_path),
    ) as c:
        rows = await c.fetchall()
    for r in rows[keep:]:
        try:
            Path(r["version_path"]).unlink(missing_ok=True)
        except OSError:
            pass
        await db.execute("DELETE FROM file_versions WHERE id = ?", (r["id"],))
    await db.commit()
    return version_id


# ── quota helpers ─────────────────────────────────────────────────────────────

async def _get_quota_bytes(db) -> int | None:
    async with db.execute(
        "SELECT value FROM config WHERE key = 'storage_quota_bytes'"
    ) as cur:
        row = await cur.fetchone()
    return int(row["value"]) if row else None


async def _total_used_bytes() -> int:
    def _walk() -> int:
        total = 0
        for root_dir in (USERS_ROOT, SHARES_ROOT):
            if root_dir.exists():
                for p in root_dir.rglob("*"):
                    if p.is_file():
                        try:
                            total += p.stat().st_size
                        except OSError:
                            pass
        return total
    return await asyncio.to_thread(_walk)


# ── models ────────────────────────────────────────────────────────────────────

class FileEntry(BaseModel):
    name: str
    path: str
    is_dir: bool
    size: int | None
    mime_type: str | None
    modified_at: float | None


class MoveRequest(BaseModel):
    destination: str


class QuotaRequest(BaseModel):
    quota_bytes: int | None


# ── routes ────────────────────────────────────────────────────────────────────

@router.get("/list", response_model=list[FileEntry])
async def list_dir(
    path: str = "",
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    space = await resolve_space(db, user, share_id)
    target = safe_path(path, space.root)
    if not target.exists() or not target.is_dir():
        raise HTTPException(404, "Directory not found")

    # First gate: can the user read the directory itself?
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_READ)

    entries = []
    for entry in sorted(target.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower())):
        rel = str(entry.relative_to(space.root))
        # Filter children by per-node ACL — explicit deny on a child hides it
        if not await check(db, user=user, space=space, rel_path=rel, action=Perm.FILES_READ):
            continue
        stat = entry.stat()
        mime, _ = mimetypes.guess_type(entry.name)
        entries.append(FileEntry(
            name=entry.name, path=rel, is_dir=entry.is_dir(),
            size=stat.st_size if entry.is_file() else None,
            mime_type=mime, modified_at=stat.st_mtime,
        ))
    return entries


@router.get("/download/{path:path}")
async def download(
    request: Request,
    path: str,
    share_id: int | None = None,
    archive: str | None = None,  # 'zip' to stream a folder as a ZIP archive
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_READ)
    target = safe_path(path, space.root)
    if not target.exists():
        raise HTTPException(404, "Not found")

    if target.is_dir() or archive == "zip":
        if not target.is_dir():
            raise HTTPException(400, "archive=zip is only valid for folders")
        return await _download_zip(request, db, user, space, target, path, share_id)

    if not target.is_file():
        raise HTTPException(404, "File not found")
    mime, _ = mimetypes.guess_type(target.name)
    encoded_name = quote(target.name)
    await audit.log(
        db, request=request, user=user, action="files.download",
        target_kind="file", target_path=path, share_id=share_id,
        details={"size": target.stat().st_size},
    )
    return StreamingResponse(
        _stream_file(target),
        media_type=mime or "application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
    )


async def _download_zip(
    request: Request, db, user: UserCtx, space: Space,
    folder: Path, rel_root: str, share_id: int | None,
) -> StreamingResponse:
    """Stream `folder` (recursively) as a ZIP. ACL is applied per entry."""
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
    tmp_path = Path(tmp.name)
    tmp.close()

    included = 0
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for root, dirs, files in os.walk(folder):
                root_p = Path(root)
                # Filter directories that the user can't read (also prunes recursion)
                kept_dirs = []
                for d in dirs:
                    rel = str((root_p / d).relative_to(space.root))
                    if await check(db, user=user, space=space, rel_path=rel, action=Perm.FILES_READ):
                        kept_dirs.append(d)
                dirs[:] = kept_dirs

                for f in files:
                    full = root_p / f
                    rel = str(full.relative_to(space.root))
                    if not await check(db, user=user, space=space, rel_path=rel, action=Perm.FILES_READ):
                        continue
                    arc = str(full.relative_to(folder))
                    zf.write(full, arc)
                    included += 1
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    name = (folder.name or "archive") + ".zip"
    encoded = quote(name)
    size = tmp_path.stat().st_size

    await audit.log(
        db, request=request, user=user, action="files.download",
        target_kind="folder", target_path=rel_root, share_id=share_id,
        details={"archive": "zip", "size": size, "entries": included},
    )

    async def _stream():
        try:
            with open(tmp_path, "rb") as fh:
                while chunk := fh.read(CHUNK):
                    yield chunk
        finally:
            tmp_path.unlink(missing_ok=True)

    return StreamingResponse(
        _stream(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
            "Content-Length": str(size),
        },
    )


@router.post("/copy/{path:path}")
async def copy(
    request: Request,
    path: str,
    body: "MoveRequest",
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    """Copy a file or folder within the same space."""
    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_READ)
    await require(db, user=user, space=space, rel_path=_parent_path(body.destination), action=Perm.FILES_WRITE)

    src = safe_path(path, space.root)
    dst = safe_path(body.destination, space.root)
    if not src.exists():
        raise HTTPException(404, "Source not found")
    if dst.exists():
        raise HTTPException(409, "Destination already exists")

    # Quota
    quota = await _get_quota_bytes(db)
    if quota is not None:
        used = await _total_used_bytes()
        if used + _size_of(src) > quota:
            raise HTTPException(507, "Copy would exceed storage quota")

    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst)
    else:
        shutil.copy2(src, dst)

    schedule_index(dst)
    await audit.log(
        db, request=request, user=user, action="files.copy",
        target_kind="folder" if src.is_dir() else "file",
        target_path=body.destination, share_id=share_id,
        details={"from": path, "to": body.destination},
    )
    return {"copied": {"from": path, "to": body.destination}}


def _size_of(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    total = 0
    for f in p.rglob("*"):
        if f.is_file():
            try: total += f.stat().st_size
            except OSError: pass
    return total


# ── versions ─────────────────────────────────────────────────────────────────

@router.get("/versions")
async def list_versions(
    path: str,
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_READ)

    scope, sid, owner_id = _space_key(space)
    async with db.execute(
        """
        SELECT id, size, mime_type, created_at, created_by
        FROM file_versions
        WHERE scope = ? AND share_id IS ? AND space_owner_id = ? AND rel_path = ?
        ORDER BY created_at DESC
        """,
        (scope, sid, owner_id, path),
    ) as cur:
        rows = [dict(r) for r in await cur.fetchall()]
    return rows


@router.post("/revert")
async def revert(
    request: Request,
    path: str,
    version_id: int,
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    """Restore `path` from a saved version. Current content (if any) is itself versioned first."""
    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_WRITE)

    scope, sid, owner_id = _space_key(space)
    async with db.execute(
        """
        SELECT id, version_path FROM file_versions
        WHERE id = ? AND scope = ? AND share_id IS ? AND space_owner_id = ? AND rel_path = ?
        """,
        (version_id, scope, sid, owner_id, path),
    ) as cur:
        version = await cur.fetchone()
    if not version:
        raise HTTPException(404, "Version not found")
    src = Path(version["version_path"])
    if not src.exists():
        raise HTTPException(500, "Version file missing from disk")

    target = safe_path(path, space.root)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Save current as a new version before overwriting
    if target.exists() and target.is_file():
        await _save_version(db, space, target, path, user)

    shutil.copy2(src, target)
    schedule_index(target)
    await audit.log(
        db, request=request, user=user, action="files.revert",
        target_kind="file", target_path=path, share_id=share_id,
        details={"version_id": version_id},
    )
    return {"reverted": path, "from_version": version_id}


@router.post("/upload")
async def upload(
    request: Request,
    files: list[UploadFile],
    path: str = "",
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    quota = await _get_quota_bytes(db)
    if quota is not None:
        used = await _total_used_bytes()
        if used >= quota:
            raise HTTPException(507, "Storage quota exceeded")
    else:
        used = 0

    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_WRITE)

    target_dir = safe_path(path, space.root)
    target_dir.mkdir(parents=True, exist_ok=True)

    remaining = (quota - used) if quota is not None else None

    saved = []
    for file in files:
        safe_name = Path(file.filename or "").name
        if not safe_name or safe_name in (".", "..") or "\x00" in safe_name:
            raise HTTPException(400, f"Invalid filename: {file.filename!r}")

        dest = target_dir / safe_name
        # Version existing file before overwriting
        if dest.exists() and dest.is_file():
            rel_dest = str(dest.relative_to(space.root))
            await _save_version(db, space, dest, rel_dest, user)

        size = 0
        sniffed = False
        async with aiofiles.open(dest, "wb") as f:
            while chunk := await file.read(CHUNK):
                if not sniffed:
                    sniffed = True
                    blocked = _sniff_blocked(chunk, safe_name)
                    if blocked:
                        await f.close()
                        dest.unlink(missing_ok=True)
                        await audit.log(
                            db, request=request, user=user, action="files.upload_blocked",
                            result="fail", target_path=safe_name, share_id=share_id,
                            details={"reason": blocked},
                        )
                        raise HTTPException(
                            415, f"File rejected: {blocked} is not allowed"
                        )
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    dest.unlink(missing_ok=True)
                    raise HTTPException(
                        413, f"File too large (max {settings.max_upload_bytes // 1024 // 1024} MB)"
                    )
                if remaining is not None:
                    remaining -= len(chunk)
                    if remaining < 0:
                        dest.unlink(missing_ok=True)
                        raise HTTPException(507, "Storage quota exceeded during upload")
                await f.write(chunk)
        schedule_index(dest)
        saved.append(safe_name)
        await audit.log(
            db, request=request, user=user, action="files.upload",
            target_kind="file", target_path=f"{path.rstrip('/')}/{safe_name}".lstrip("/"),
            share_id=share_id, details={"size": size},
        )
    return {"uploaded": saved}


@router.delete("/delete/{path:path}")
async def delete(
    request: Request,
    path: str,
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_DELETE)

    target = safe_path(path, space.root)
    if not target.exists():
        raise HTTPException(404, "Not found")

    mime, _ = mimetypes.guess_type(target.name) if target.is_file() else (None, None)
    size = target.stat().st_size if target.is_file() else None

    TRASH_ROOT.mkdir(parents=True, exist_ok=True)

    cursor = await db.execute(
        "INSERT INTO trash(user_id, share_id, name, original_path, is_dir, size, mime_type, trashed_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (user.id, share_id, target.name, str(target.relative_to(space.root)),
         int(target.is_dir()), size, mime, time.time()),
    )
    trash_id = cursor.lastrowid
    await db.commit()

    shutil.move(str(target), str(TRASH_ROOT / str(trash_id)))

    rel = str(target.relative_to(STORAGE))
    if target.is_dir():
        await db.execute(
            "DELETE FROM file_fts WHERE file_id IN (SELECT id FROM files WHERE path LIKE ?)",
            (rel + "%",),
        )
        await db.execute("DELETE FROM files WHERE path LIKE ?", (rel + "%",))
    else:
        await db.execute(
            "DELETE FROM file_fts WHERE file_id IN (SELECT id FROM files WHERE path = ?)", (rel,)
        )
        await db.execute("DELETE FROM files WHERE path = ?", (rel,))
    await db.commit()

    await audit.log(
        db, request=request, user=user, action="files.delete",
        target_kind="trash", target_id=trash_id, target_path=path, share_id=share_id,
        details={"size": size, "is_dir": bool(target.is_dir())},
    )
    return {"trashed": str(target.relative_to(space.root)), "trash_id": trash_id}


@router.post("/mkdir")
async def mkdir(
    request: Request,
    path: str,
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    space = await resolve_space(db, user, share_id)
    # mkdir creates inside the parent → need write on the parent
    await require(db, user=user, space=space, rel_path=_parent_path(path), action=Perm.FILES_WRITE)

    target = safe_path(path, space.root)
    if target.exists():
        raise HTTPException(409, "Already exists")
    target.mkdir(parents=True)
    await audit.log(
        db, request=request, user=user, action="files.mkdir",
        target_kind="folder", target_path=path, share_id=share_id,
    )
    return {"created": str(target.relative_to(space.root))}


@router.post("/move/{path:path}")
async def move(
    request: Request,
    path: str,
    body: MoveRequest,
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    space = await resolve_space(db, user, share_id)
    # Move = remove from src + create at dst
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_DELETE)
    await require(db, user=user, space=space, rel_path=_parent_path(body.destination), action=Perm.FILES_WRITE)

    src = safe_path(path, space.root)
    dst = safe_path(body.destination, space.root)
    if not src.exists():
        raise HTTPException(404, "Source not found")
    if dst.exists():
        raise HTTPException(409, "Destination already exists")

    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))

    old_rel = str(src.relative_to(STORAGE))
    new_rel = str(dst.relative_to(STORAGE))
    await db.execute(
        "UPDATE files SET path=?, name=?, parent_path=? WHERE path=?",
        (new_rel, dst.name, str(dst.parent.relative_to(STORAGE)), old_rel),
    )
    await db.commit()
    schedule_index(dst)
    await audit.log(
        db, request=request, user=user, action="files.move",
        target_kind="file" if dst.is_file() else "folder",
        target_path=body.destination, share_id=share_id,
        details={"from": path, "to": body.destination},
    )
    return {"moved": {"from": old_rel, "to": new_rel}}


@router.get("/search")
async def search(
    q: str,
    path: str = "",
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    q = q.strip()
    if len(q) < 2:
        return []
    if len(q) > 200:
        raise HTTPException(400, "Query too long")

    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_READ)

    results = []
    root_rel = str(space.root.relative_to(STORAGE))
    scope = (root_rel + "/" + path.lstrip("/")).rstrip("/") + "%"
    like = f"%{q}%"

    async with db.execute(
        "SELECT path, name, is_dir, size, mime_type, modified_at FROM files "
        "WHERE name LIKE ? AND path LIKE ? LIMIT 100",
        (like, scope),
    ) as cur:
        async for row in cur:
            results.append({**dict(row), "match_type": "name"})

    fts_q = _fts_escape(q)
    async with db.execute(
        """
        SELECT f.path, f.name, f.is_dir, f.size, f.mime_type, f.modified_at,
               snippet(file_fts, 0, x'02', x'03', '…', 20) AS snippet
        FROM file_fts
        JOIN files f ON f.id = file_fts.file_id
        WHERE file_fts MATCH ? AND f.path LIKE ?
        LIMIT 100
        """,
        (fts_q, scope),
    ) as cur:
        async for row in cur:
            d = dict(row)
            if d.get("snippet"):
                d["snippet"] = (
                    html.escape(d["snippet"])
                    .replace("&#x02;", "<b>")
                    .replace("&#x03;", "</b>")
                    .replace("\x02", "<b>")
                    .replace("\x03", "</b>")
                )
            results.append({**d, "match_type": "content"})

    seen: dict[str, dict] = {}
    for r in results:
        p = r["path"]
        rel = p[len(root_rel):].lstrip("/")
        # Per-node ACL: skip files the user can't read
        if not await check(db, user=user, space=space, rel_path=rel, action=Perm.FILES_READ):
            continue
        r["path"] = rel
        if p not in seen or r["match_type"] == "content":
            seen[p] = r

    return list(seen.values())


# ── trash ─────────────────────────────────────────────────────────────────────

@router.get("/trash")
async def list_trash(user: UserCtx = Depends(require_auth), db=Depends(get_db)):
    async with db.execute(
        "SELECT id, share_id, name, original_path, is_dir, size, mime_type, trashed_at"
        " FROM trash WHERE user_id = ? ORDER BY trashed_at DESC",
        (user.id,),
    ) as cur:
        return [dict(r) for r in await cur.fetchall()]


@router.post("/trash/{trash_id}/restore")
async def restore_trash(
    trash_id: int,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    async with db.execute(
        "SELECT * FROM trash WHERE id = ? AND user_id = ?", (trash_id, user.id)
    ) as cur:
        item = await cur.fetchone()
    if not item:
        raise HTTPException(404, "Trash item not found")

    space = await resolve_space(db, user, item["share_id"])
    # Restoring requires write at the destination's parent.
    await require(
        db, user=user, space=space,
        rel_path=_parent_path(item["original_path"]),
        action=Perm.FILES_WRITE,
    )

    dest = safe_path(item["original_path"], space.root)
    if dest.exists():
        raise HTTPException(409, f"'{item['name']}' already exists at the original location")

    trash_path = TRASH_ROOT / str(trash_id)
    if not trash_path.exists():
        raise HTTPException(500, "Trash file missing from disk")

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(trash_path), str(dest))

    await db.execute("DELETE FROM trash WHERE id = ?", (trash_id,))
    await db.commit()

    if dest.is_file():
        schedule_index(dest)

    return {"restored": item["original_path"]}


@router.delete("/trash/{trash_id}")
async def delete_trash_item(
    trash_id: int,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    async with db.execute(
        "SELECT id FROM trash WHERE id = ? AND user_id = ?", (trash_id, user.id)
    ) as cur:
        item = await cur.fetchone()
    if not item:
        raise HTTPException(404, "Trash item not found")

    trash_path = TRASH_ROOT / str(trash_id)
    if trash_path.is_dir():
        shutil.rmtree(trash_path, ignore_errors=True)
    else:
        trash_path.unlink(missing_ok=True)

    await db.execute("DELETE FROM trash WHERE id = ?", (trash_id,))
    await db.commit()
    return {"deleted": trash_id}


@router.delete("/trash")
async def empty_trash(user: UserCtx = Depends(require_auth), db=Depends(get_db)):
    async with db.execute(
        "SELECT id FROM trash WHERE user_id = ?", (user.id,)
    ) as cur:
        items = await cur.fetchall()

    for item in items:
        trash_path = TRASH_ROOT / str(item["id"])
        if trash_path.is_dir():
            shutil.rmtree(trash_path, ignore_errors=True)
        else:
            trash_path.unlink(missing_ok=True)

    await db.execute("DELETE FROM trash WHERE user_id = ?", (user.id,))
    await db.commit()
    return {"deleted": len(items)}


# ── storage quota (admin) ─────────────────────────────────────────────────────

@router.get("/quota")
async def get_quota(
    user: UserCtx = Depends(_system_guard("quota:manage")),
    db=Depends(get_db),
):
    quota = await _get_quota_bytes(db)
    used = await _total_used_bytes()
    return {"quota_bytes": quota, "used_bytes": used}


@router.post("/quota")
async def set_quota(
    request: Request,
    body: QuotaRequest,
    user: UserCtx = Depends(_system_guard("quota:manage")),
    db=Depends(get_db),
):
    if body.quota_bytes is not None and body.quota_bytes <= 0:
        raise HTTPException(400, "Quota must be a positive number of bytes")
    if body.quota_bytes is None:
        await db.execute("DELETE FROM config WHERE key = 'storage_quota_bytes'")
    else:
        await db.execute(
            "INSERT OR REPLACE INTO config(key, value) VALUES('storage_quota_bytes', ?)",
            (str(body.quota_bytes),),
        )
    await db.commit()
    await audit.log(
        db, request=request, user=user, action="admin.quota_changed",
        details={"quota_bytes": body.quota_bytes},
    )
    return {"quota_bytes": body.quota_bytes}

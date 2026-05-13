"""Public links: создание авторизованным пользователем, использование анонимно.

Маршруты:
  - POST   /api/links               — создать ссылку
  - GET    /api/links               — список своих
  - DELETE /api/links/{token}       — отозвать

  - GET    /p/{token}               — анонимный download (файл или zip папки)
  - POST   /p/{token}/upload        — drop-box (если permission='upload')
"""

from __future__ import annotations

import mimetypes
import os
import secrets
import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from typing import AsyncIterator
from urllib.parse import quote

import aiofiles
import bcrypt
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, field_validator

import audit
from auth import CurrentUser, require_auth
from config import settings
from database import get_db
from indexer import schedule_index
from paths import SHARES_ROOT, USERS_ROOT, safe_path
from permissions import Perm, Space, check, require, resolve_space
from storage import _sniff_blocked

CHUNK = 256 * 1024


# ── models ────────────────────────────────────────────────────────────────────

class CreateLink(BaseModel):
    share_id: int | None = None
    target_path: str = ""
    permission: str = "read"  # 'read' | 'upload'
    password: str | None = None
    expires_in_seconds: int | None = None
    max_uses: int | None = None

    @field_validator("permission")
    @classmethod
    def _perm(cls, v):
        if v not in ("read", "upload"):
            raise ValueError("permission must be 'read' or 'upload'")
        return v


# ── helpers ───────────────────────────────────────────────────────────────────

def _gen_token() -> str:
    return secrets.token_urlsafe(16)


def _space_root_for(scope: str, share_id: int | None, owner_username: str) -> Path:
    if scope == "share":
        return (SHARES_ROOT / str(share_id)).resolve()
    return (USERS_ROOT / owner_username).resolve()


async def _resolve_link(token: str, db) -> dict:
    async with db.execute(
        "SELECT * FROM public_links WHERE token = ?", (token,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Link not found")
    link = dict(row)

    if link["revoked_at"]:
        raise HTTPException(410, "Link has been revoked")
    if link["expires_at"] and link["expires_at"] < time.time():
        raise HTTPException(410, "Link has expired")
    if link["max_uses"] is not None and link["used_count"] >= link["max_uses"]:
        raise HTTPException(410, "Link has reached its usage limit")
    return link


async def _link_owner_username(db, owner_id: int) -> str:
    async with db.execute("SELECT username FROM users WHERE id = ?", (owner_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(500, "Link owner missing")
    return row["username"]


def _check_password(link: dict, given: str | None) -> None:
    if link["password_hash"]:
        if not given:
            raise HTTPException(401, "Password required")
        if not bcrypt.checkpw(given.encode(), link["password_hash"].encode()):
            raise HTTPException(401, "Wrong password")


# ── authenticated CRUD ───────────────────────────────────────────────────────

router = APIRouter(prefix="/api/links", tags=["public-links"])


@router.post("")
async def create_link(
    user: CurrentUser,
    request: Request,
    body: CreateLink,
    db=Depends(get_db),
):
    # User must have files:share on the target node
    space = await resolve_space(db, user, body.share_id)
    await require(db, user=user, space=space, rel_path=body.target_path, action=Perm.FILES_SHARE)

    # Sanity check the path exists
    target = safe_path(body.target_path, space.root)
    if not target.exists():
        raise HTTPException(404, "Target path does not exist")
    if body.permission == "upload" and not target.is_dir():
        raise HTTPException(400, "Upload links require a folder as target")

    token = _gen_token()
    expires_at = (time.time() + body.expires_in_seconds) if body.expires_in_seconds else None
    pwd_hash = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode() if body.password else None

    await db.execute(
        """
        INSERT INTO public_links(token, owner_id, scope, share_id, target_path,
                                  permission, password_hash, expires_at, max_uses)
        VALUES(?,?,?,?,?,?,?,?,?)
        """,
        (token, user.id, space.kind, body.share_id, body.target_path,
         body.permission, pwd_hash, expires_at, body.max_uses),
    )
    await db.commit()
    await audit.log(
        db, request=request, user=user, action="links.create",
        target_kind="link", target_id=token, target_path=body.target_path,
        share_id=body.share_id,
        details={
            "permission": body.permission,
            "expires_at": expires_at,
            "max_uses": body.max_uses,
            "password_set": bool(pwd_hash),
        },
    )
    return {
        "token": token,
        "url_path": f"/p/{token}",
        "permission": body.permission,
        "expires_at": expires_at,
        "max_uses": body.max_uses,
        "password_set": bool(pwd_hash),
    }


@router.get("")
async def list_links(user: CurrentUser, db=Depends(get_db)):
    async with db.execute(
        """
        SELECT token, scope, share_id, target_path, permission,
               (password_hash IS NOT NULL) AS password_set,
               expires_at, max_uses, used_count, created_at, revoked_at
        FROM public_links
        WHERE owner_id = ?
        ORDER BY created_at DESC
        """,
        (user.id,),
    ) as cur:
        rows = [dict(r) for r in await cur.fetchall()]
    return rows


@router.delete("/{token}")
async def revoke_link(token: str, user: CurrentUser, request: Request, db=Depends(get_db)):
    async with db.execute(
        "SELECT owner_id FROM public_links WHERE token = ?", (token,)
    ) as cur:
        row = await cur.fetchone()
    if not row or row["owner_id"] != user.id:
        raise HTTPException(404, "Link not found")
    await db.execute(
        "UPDATE public_links SET revoked_at = unixepoch('subsec') WHERE token = ?",
        (token,),
    )
    await db.commit()
    await audit.log(
        db, request=request, user=user, action="links.revoke",
        target_kind="link", target_id=token,
    )
    return {"ok": True}


# ── anonymous endpoints ──────────────────────────────────────────────────────

anonymous_router = APIRouter(prefix="/p", tags=["public-links"])


async def _stream_file(path: Path) -> AsyncIterator[bytes]:
    async with aiofiles.open(path, "rb") as f:
        while chunk := await f.read(CHUNK):
            yield chunk


@anonymous_router.get("/{token}")
async def public_download(
    request: Request,
    token: str,
    p: str | None = Query(None, description="Password if the link is password-protected"),
    db=Depends(get_db),
):
    link = await _resolve_link(token, db)
    if link["permission"] != "read":
        raise HTTPException(403, "This link is upload-only")
    _check_password(link, p)

    username = await _link_owner_username(db, link["owner_id"])
    root = _space_root_for(link["scope"], link["share_id"], username)
    target = safe_path(link["target_path"], root)
    if not target.exists():
        raise HTTPException(404, "File no longer exists")

    await db.execute(
        "UPDATE public_links SET used_count = used_count + 1 WHERE token = ?", (token,)
    )
    await db.commit()
    await audit.log(
        db, request=request, action="links.download",
        target_kind="link", target_id=token, target_path=link["target_path"],
        share_id=link["share_id"],
    )

    if target.is_dir():
        return await _stream_zip(target, link["target_path"] or "archive")
    mime, _ = mimetypes.guess_type(target.name)
    encoded = quote(target.name)
    return StreamingResponse(
        _stream_file(target),
        media_type=mime or "application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
    )


async def _stream_zip(folder: Path, name_hint: str) -> StreamingResponse:
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
    tmp_path = Path(tmp.name)
    tmp.close()
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for root, _, files in os.walk(folder):
                root_p = Path(root)
                for f in files:
                    full = root_p / f
                    arc = str(full.relative_to(folder))
                    zf.write(full, arc)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    name = (Path(name_hint).name or "archive") + ".zip"
    encoded = quote(name)
    size = tmp_path.stat().st_size

    async def _gen():
        try:
            with open(tmp_path, "rb") as fh:
                while chunk := fh.read(CHUNK):
                    yield chunk
        finally:
            tmp_path.unlink(missing_ok=True)

    return StreamingResponse(
        _gen(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
            "Content-Length": str(size),
        },
    )


@anonymous_router.post("/{token}/upload")
async def public_upload(
    request: Request,
    token: str,
    files: list[UploadFile],
    p: str | None = Form(None, description="Password if the link is password-protected"),
    db=Depends(get_db),
):
    link = await _resolve_link(token, db)
    if link["permission"] != "upload":
        raise HTTPException(403, "This link is read-only")
    _check_password(link, p)

    username = await _link_owner_username(db, link["owner_id"])
    root = _space_root_for(link["scope"], link["share_id"], username)
    target_dir = safe_path(link["target_path"], root)
    if not target_dir.is_dir():
        raise HTTPException(400, "Target is not a directory")

    saved = []
    for file in files:
        safe_name = Path(file.filename or "").name
        if not safe_name or safe_name in (".", "..") or "\x00" in safe_name:
            raise HTTPException(400, f"Invalid filename: {file.filename!r}")
        dest = target_dir / safe_name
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
                            db, request=request, action="links.upload_blocked",
                            result="fail", target_id=token, target_path=link["target_path"],
                            share_id=link["share_id"],
                            details={"reason": blocked, "filename": safe_name},
                        )
                        raise HTTPException(415, f"File rejected: {blocked} is not allowed")
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    dest.unlink(missing_ok=True)
                    raise HTTPException(413, "File too large")
                await f.write(chunk)
        schedule_index(dest)
        saved.append({"name": safe_name, "size": size})

    await db.execute(
        "UPDATE public_links SET used_count = used_count + 1 WHERE token = ?", (token,)
    )
    await db.commit()
    await audit.log(
        db, request=request, action="links.upload",
        target_kind="link", target_id=token, target_path=link["target_path"],
        share_id=link["share_id"], details={"files": saved},
    )
    return {"uploaded": saved}

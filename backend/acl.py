"""ACL entry CRUD.

Только владелец пространства (или владелец шары) может создавать/удалять
ACL-записи. Для шары — это `shares.owner_id`; для personal — это сам пользователь.
"""

import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator

import audit
from auth import CurrentUser, require_auth
from database import get_db
from permissions import Perm, resolve_space


router = APIRouter(
    prefix="/api/acl",
    tags=["acl"],
    dependencies=[Depends(require_auth)],
)


_VALID_PERMS = {p.value for p in Perm if p.value.startswith("files:")}
_VALID_SHARE_ROLES = {"share:owner", "share:editor", "share:viewer"}


class ACLEntry(BaseModel):
    share_id: int | None = None
    target_path: str = ""
    principal_type: Literal["user", "share_role"]
    principal_id: str  # user.id as string OR role name like 'share:editor'
    permission: str    # 'files:read' | 'files:write' | 'files:delete' | 'files:share'
    mode: Literal["allow", "deny"]
    propagate: bool = True

    @field_validator("permission")
    @classmethod
    def _check_perm(cls, v):
        if v not in _VALID_PERMS:
            raise ValueError(f"permission must be one of {sorted(_VALID_PERMS)}")
        return v


async def _assert_owner(db, user, share_id: int | None) -> None:
    """Only the space owner can change ACL on it."""
    if share_id is None:
        return  # caller's personal space — they're the owner
    async with db.execute("SELECT owner_id FROM shares WHERE id = ?", (share_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Share not found")
    if row["owner_id"] != user.id:
        raise HTTPException(403, "Only the share owner can manage ACL")


@router.get("")
async def list_acl(
    user: CurrentUser,
    share_id: int | None = None,
    path: str = "",
    db=Depends(get_db),
):
    """List ACL entries on a node. Path acts as a filter; empty = all entries on this space."""
    space = await resolve_space(db, user, share_id)

    where = ["scope = ?"]
    params: list = [space.kind]
    if space.kind == "share":
        where.append("share_id = ?")
        params.append(share_id)
    else:
        where.append("share_id IS NULL")
    if path:
        where.append("target_path = ?")
        params.append(path)

    async with db.execute(
        f"SELECT id, scope, share_id, target_path, principal_type, principal_id, "
        f"permission, mode, propagate, created_at FROM acl "
        f"WHERE {' AND '.join(where)} ORDER BY target_path, principal_type, principal_id",
        params,
    ) as cur:
        rows = [dict(r) for r in await cur.fetchall()]

    # Enrich principal name for UI
    for r in rows:
        if r["principal_type"] == "user":
            async with db.execute(
                "SELECT username FROM users WHERE id = ?", (int(r["principal_id"]),)
            ) as cur:
                u = await cur.fetchone()
            r["principal_label"] = u["username"] if u else f"<user #{r['principal_id']}>"
        else:
            r["principal_label"] = r["principal_id"]
    return rows


@router.post("")
async def add_acl(
    user: CurrentUser,
    request: Request,
    body: ACLEntry,
    db=Depends(get_db),
):
    space = await resolve_space(db, user, body.share_id)
    await _assert_owner(db, user, body.share_id)

    if body.principal_type == "share_role":
        if body.principal_id not in _VALID_SHARE_ROLES:
            raise HTTPException(400, f"Invalid share role: {body.principal_id}")
    else:
        try:
            uid = int(body.principal_id)
        except ValueError:
            raise HTTPException(400, "principal_id must be a user id (integer)")
        async with db.execute("SELECT 1 FROM users WHERE id = ?", (uid,)) as cur:
            if not await cur.fetchone():
                raise HTTPException(404, f"User #{uid} not found")

    await db.execute(
        """
        INSERT INTO acl(scope, share_id, target_path, principal_type, principal_id,
                        permission, mode, propagate, created_at, created_by)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        """,
        (space.kind, body.share_id, body.target_path,
         body.principal_type, body.principal_id,
         body.permission, body.mode, int(body.propagate),
         time.time(), user.id),
    )
    await db.commit()
    async with db.execute("SELECT last_insert_rowid() AS id") as cur:
        row = await cur.fetchone()
    new_id = row["id"]
    await audit.log(
        db, request=request, user=user, action="acl.add",
        target_kind="acl", target_id=new_id, target_path=body.target_path,
        share_id=body.share_id,
        details={
            "principal_type": body.principal_type,
            "principal_id": body.principal_id,
            "permission": body.permission,
            "mode": body.mode,
            "propagate": body.propagate,
        },
    )
    return {"id": new_id}


@router.delete("/{entry_id}")
async def remove_acl(
    user: CurrentUser,
    request: Request,
    entry_id: int,
    db=Depends(get_db),
):
    async with db.execute(
        "SELECT scope, share_id, target_path FROM acl WHERE id = ?", (entry_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "ACL entry not found")

    await _assert_owner(db, user, row["share_id"])
    await db.execute("DELETE FROM acl WHERE id = ?", (entry_id,))
    await db.commit()
    await audit.log(
        db, request=request, user=user, action="acl.remove",
        target_kind="acl", target_id=entry_id,
        target_path=row["target_path"], share_id=row["share_id"],
    )
    return {"ok": True}

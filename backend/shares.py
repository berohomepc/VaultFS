import secrets
import string
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import audit
from auth import CurrentUser, require_auth
from config import settings
from database import get_db

router = APIRouter(prefix="/api/shares", tags=["shares"])

SHARES_ROOT = Path(settings.storage_path) / "shares"

# L-4: longer invite code — 12 chars gives 36^12 ≈ 4.7×10^18 combinations
_ALPHABET = string.ascii_uppercase + string.digits


def _gen_code() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(12))


SHARE_ROLES = ("editor", "viewer")  # owner is implicit via shares.owner_id


class CreateBody(BaseModel):
    name: str


class JoinBody(BaseModel):
    invite_code: str


class MemberRoleBody(BaseModel):
    role: str  # 'editor' | 'viewer'


@router.get("")
async def list_shares(user: CurrentUser, db=Depends(get_db)):
    async with db.execute(
        """
        SELECT s.id, s.name, s.invite_code,
               (s.owner_id = :uid) AS is_owner,
               u.username AS owner_username,
               COALESCE(sm.role, CASE WHEN s.owner_id = :uid THEN 'owner' END) AS role
        FROM shares s
        JOIN users u                ON u.id = s.owner_id
        LEFT JOIN share_members sm  ON sm.share_id = s.id AND sm.user_id = :uid
        WHERE s.owner_id = :uid
           OR s.id IN (SELECT share_id FROM share_members WHERE user_id = :uid)
        ORDER BY s.created_at
        """,
        {"uid": user.id},
    ) as cur:
        rows = [dict(r) for r in await cur.fetchall()]
    return rows


@router.post("")
async def create_share(request: Request, body: CreateBody, user: CurrentUser, db=Depends(get_db)):
    code = _gen_code()
    await db.execute(
        "INSERT INTO shares(owner_id, invite_code, name, created_at) VALUES(?,?,?,?)",
        (user.id, code, body.name.strip(), time.time()),
    )
    await db.commit()
    async with db.execute("SELECT last_insert_rowid() AS id") as cur:
        row = await cur.fetchone()
    share_id = row["id"]

    (SHARES_ROOT / str(share_id)).mkdir(parents=True, exist_ok=True)
    await audit.log(
        db, request=request, user=user, action="shares.create",
        target_kind="share", target_id=share_id, share_id=share_id,
        details={"name": body.name},
    )
    return {"id": share_id, "name": body.name, "invite_code": code, "is_owner": True}


@router.post("/join")
async def join_share(request: Request, body: JoinBody, user: CurrentUser, db=Depends(get_db)):
    async with db.execute(
        "SELECT id, owner_id, name FROM shares WHERE invite_code = ?",
        (body.invite_code.strip().upper(),),
    ) as cur:
        share = await cur.fetchone()

    if not share:
        raise HTTPException(404, "Share not found — check the code")
    if share["owner_id"] == user.id:
        raise HTTPException(400, "You already own this space")

    async with db.execute(
        "SELECT 1 FROM share_members WHERE share_id = ? AND user_id = ?",
        (share["id"], user.id),
    ) as cur:
        if await cur.fetchone():
            raise HTTPException(409, "Already a member")

    await db.execute(
        "INSERT INTO share_members(share_id, user_id, joined_at) VALUES(?,?,?)",
        (share["id"], user.id, time.time()),
    )
    await db.commit()
    await audit.log(
        db, request=request, user=user, action="shares.join",
        target_kind="share", target_id=share["id"], share_id=share["id"],
    )
    return {"id": share["id"], "name": share["name"], "is_owner": False, "owner_username": None}


@router.delete("/{share_id}")
async def leave_or_delete(request: Request, share_id: int, user: CurrentUser, db=Depends(get_db)):
    async with db.execute(
        "SELECT owner_id FROM shares WHERE id = ?", (share_id,)
    ) as cur:
        share = await cur.fetchone()

    if not share:
        raise HTTPException(404, "Share not found")

    if share["owner_id"] == user.id:
        import shutil
        share_dir = SHARES_ROOT / str(share_id)
        if share_dir.exists():
            shutil.rmtree(share_dir)
        await db.execute("DELETE FROM shares WHERE id = ?", (share_id,))
        action = "shares.delete"
    else:
        async with db.execute(
            "SELECT 1 FROM share_members WHERE share_id = ? AND user_id = ?",
            (share_id, user.id),
        ) as cur:
            if not await cur.fetchone():
                raise HTTPException(403, "Not a member")
        await db.execute(
            "DELETE FROM share_members WHERE share_id = ? AND user_id = ?",
            (share_id, user.id),
        )
        action = "shares.leave"

    await db.commit()
    await audit.log(
        db, request=request, user=user, action=action,
        target_kind="share", target_id=share_id, share_id=share_id,
    )
    return {"ok": True}


async def check_share_access(share_id: int, user_id: int, db) -> None:
    """Raises 403 if user has no access to the share. (Legacy helper kept for
    use by extensions that don't yet route through permissions.resolve_space.)"""
    async with db.execute(
        """
        SELECT 1 FROM shares s
        LEFT JOIN share_members sm ON sm.share_id = s.id AND sm.user_id = ?
        WHERE s.id = ? AND (s.owner_id = ? OR sm.user_id IS NOT NULL)
        """,
        (user_id, share_id, user_id),
    ) as cur:
        if not await cur.fetchone():
            raise HTTPException(403, "No access to this shared space")


# ── share member management ───────────────────────────────────────────────────

@router.get("/{share_id}/members")
async def list_members(share_id: int, user: CurrentUser, db=Depends(get_db)):
    """List members of a share. Visible to anyone with access to the share."""
    async with db.execute("SELECT owner_id FROM shares WHERE id = ?", (share_id,)) as cur:
        share = await cur.fetchone()
    if not share:
        raise HTTPException(404, "Share not found")

    # Caller must have access
    is_owner = share["owner_id"] == user.id
    if not is_owner:
        async with db.execute(
            "SELECT 1 FROM share_members WHERE share_id = ? AND user_id = ?",
            (share_id, user.id),
        ) as cur:
            if not await cur.fetchone():
                raise HTTPException(403, "Not a member")

    async with db.execute(
        """
        SELECT u.id AS user_id, u.username, sm.role, sm.joined_at
        FROM share_members sm
        JOIN users u ON u.id = sm.user_id
        WHERE sm.share_id = ?
        ORDER BY sm.joined_at
        """,
        (share_id,),
    ) as cur:
        members = [dict(r) for r in await cur.fetchall()]

    async with db.execute(
        "SELECT id, username FROM users WHERE id = ?", (share["owner_id"],)
    ) as cur:
        owner_row = await cur.fetchone()

    return {
        "owner": {"user_id": owner_row["id"], "username": owner_row["username"], "role": "owner"},
        "members": members,
    }


@router.patch("/{share_id}/members/{user_id}")
async def set_member_role(
    request: Request,
    share_id: int, user_id: int,
    body: MemberRoleBody, user: CurrentUser, db=Depends(get_db),
):
    """Change a member's role inside a share. Only the share owner can do this."""
    if body.role not in SHARE_ROLES:
        raise HTTPException(400, f"Role must be one of: {', '.join(SHARE_ROLES)}")

    async with db.execute("SELECT owner_id FROM shares WHERE id = ?", (share_id,)) as cur:
        share = await cur.fetchone()
    if not share:
        raise HTTPException(404, "Share not found")
    if share["owner_id"] != user.id:
        raise HTTPException(403, "Only the share owner can change member roles")
    if user_id == share["owner_id"]:
        raise HTTPException(400, "Cannot change the owner's role")

    cur = await db.execute(
        "UPDATE share_members SET role = ? WHERE share_id = ? AND user_id = ?",
        (body.role, share_id, user_id),
    )
    await db.commit()
    if cur.rowcount == 0:
        raise HTTPException(404, "Member not found in this share")
    await audit.log(
        db, request=request, user=user, action="shares.member_role_changed",
        target_kind="user", target_id=user_id, share_id=share_id,
        details={"new_role": body.role},
    )
    return {"share_id": share_id, "user_id": user_id, "role": body.role}


@router.delete("/{share_id}/members/{user_id}")
async def kick_member(
    request: Request,
    share_id: int, user_id: int, user: CurrentUser, db=Depends(get_db),
):
    """Remove a member from a share. Only the share owner can do this."""
    async with db.execute("SELECT owner_id FROM shares WHERE id = ?", (share_id,)) as cur:
        share = await cur.fetchone()
    if not share:
        raise HTTPException(404, "Share not found")
    if share["owner_id"] != user.id:
        raise HTTPException(403, "Only the share owner can remove members")
    if user_id == share["owner_id"]:
        raise HTTPException(400, "Cannot remove the owner")

    await db.execute(
        "DELETE FROM share_members WHERE share_id = ? AND user_id = ?",
        (share_id, user_id),
    )
    await db.commit()
    await audit.log(
        db, request=request, user=user, action="shares.member_kicked",
        target_kind="user", target_id=user_id, share_id=share_id,
    )
    return {"ok": True}

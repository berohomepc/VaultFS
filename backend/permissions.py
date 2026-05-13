"""Permissions: RBAC + per-node ACL.

Содержит:
  - Perm: enum кодов разрешений.
  - Space: дескриптор пространства (personal/share) с корнем на диске.
  - check(): главная проверка доступа к узлу с правилами наследования и конфликтов.

Алгоритм check() для операции `action` на пути `path` в пространстве `space`:

  1. Personal-space: владелец пространства имеет полный доступ;
     остальные пользователи не имеют пути к чужому personal-space через API,
     поэтому здесь проверка только на принадлежность.

  2. Share-space:
     a. Владелец шары (`shares.owner_id`) — всегда allow.
     b. Определяем role участника ('share:owner' | 'share:editor' | 'share:viewer').
        Если ролей нет — default deny.
     c. Идём от `path` вверх к корню. На каждом уровне берём все ACL-записи,
        применимые к (user_id, role), permission=action и (depth==0 OR propagate).
        - Любой `deny` на текущем уровне → DENY (final).
        - Любой `allow` на текущем уровне → ALLOW (final).
        - Иначе поднимаемся на уровень выше.
     d. Если до корня не нашли ACL — fallback на permissions роли участника.

Принцип: explicit > inherited; на одном уровне deny > allow.
Это согласуется с NTFS-моделью.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from fastapi import Depends, HTTPException

from auth import UserCtx, require_auth
from database import get_db
from paths import SHARES_ROOT, USERS_ROOT


class Perm(StrEnum):
    # ── system ────────────────────────────────────────────────────────────
    USERS_MANAGE        = "users:manage"
    QUOTA_MANAGE        = "quota:manage"
    REGISTRATION_MANAGE = "registration:manage"
    AUDIT_READ          = "audit:read"
    AUDIT_EXPORT        = "audit:export"
    # ── file/space ────────────────────────────────────────────────────────
    FILES_READ   = "files:read"
    FILES_WRITE  = "files:write"
    FILES_DELETE = "files:delete"
    FILES_SHARE  = "files:share"


@dataclass(frozen=True)
class Space:
    kind: str             # 'personal' | 'share'
    share_id: int | None  # None for personal
    owner_user_id: int    # user.id for personal, shares.owner_id for share
    root: Path            # absolute root on disk
    user_role: str | None # 'share:owner' | 'share:editor' | 'share:viewer' | None


# ── system perm helpers ───────────────────────────────────────────────────────

async def get_system_perms(db, user_id: int) -> set[str]:
    async with db.execute(
        """
        SELECT DISTINCT p.code
        FROM user_roles ur
        JOIN roles r              ON r.id  = ur.role_id AND r.scope = 'system'
        JOIN role_permissions rp  ON rp.role_id = r.id
        JOIN permissions p        ON p.id  = rp.permission_id
        WHERE ur.user_id = ?
        """,
        (user_id,),
    ) as cur:
        return {row["code"] for row in await cur.fetchall()}


async def has_system_perm(db, user_id: int, perm: str) -> bool:
    return perm in await get_system_perms(db, user_id)


# ── share-role helpers ────────────────────────────────────────────────────────

async def get_share_role_perms(db, role_name: str) -> set[str]:
    async with db.execute(
        """
        SELECT p.code FROM role_permissions rp
        JOIN roles r       ON r.id = rp.role_id AND r.scope = 'share'
        JOIN permissions p ON p.id = rp.permission_id
        WHERE r.name = ?
        """,
        (role_name,),
    ) as cur:
        return {row["code"] for row in await cur.fetchall()}


async def get_share_role(db, share_id: int, user_id: int) -> str | None:
    async with db.execute("SELECT owner_id FROM shares WHERE id = ?", (share_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    if row["owner_id"] == user_id:
        return "share:owner"

    async with db.execute(
        "SELECT role FROM share_members WHERE share_id = ? AND user_id = ?",
        (share_id, user_id),
    ) as cur:
        row = await cur.fetchone()
    return f"share:{row['role']}" if row else None


async def has_share_perm(db, share_id: int, user_id: int, perm: str) -> bool:
    role = await get_share_role(db, share_id, user_id)
    if role is None:
        return False
    return perm in await get_share_role_perms(db, role)


# ── space resolution ──────────────────────────────────────────────────────────

async def resolve_space(db, user: UserCtx, share_id: int | None) -> Space:
    """Build a Space dataclass for the user's current API call.

    Raises 404 if `share_id` doesn't exist; 403 if user has no access to it.
    Personal space is always available to the calling user.
    """
    if share_id is None:
        root = USERS_ROOT / user.username
        root.mkdir(parents=True, exist_ok=True)
        return Space(
            kind="personal", share_id=None, owner_user_id=user.id,
            root=root.resolve(), user_role="share:owner",
        )

    async with db.execute("SELECT owner_id FROM shares WHERE id = ?", (share_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Share not found")

    role = await get_share_role(db, share_id, user.id)
    if role is None:
        raise HTTPException(403, "No access to this shared space")

    root = SHARES_ROOT / str(share_id)
    root.mkdir(parents=True, exist_ok=True)
    return Space(
        kind="share", share_id=share_id, owner_user_id=row["owner_id"],
        root=root.resolve(), user_role=role,
    )


# ── path helpers ──────────────────────────────────────────────────────────────

def _path_chain(rel_path: str) -> list[str]:
    """['a/b/c.txt', 'a/b', 'a', ''] — from leaf to root, inclusive."""
    parts = []
    p = rel_path.strip("/").replace("\\", "/")
    parts.append(p)
    while p:
        idx = p.rfind("/")
        if idx == -1:
            parts.append("")
            break
        p = p[:idx]
        parts.append(p)
    return parts


# ── core ACL evaluation ───────────────────────────────────────────────────────

async def _fetch_acl_chain(
    db, *, scope: str, share_id: int | None,
    chain: list[str], permission: str,
    user_id: int, role_name: str | None,
) -> list[dict]:
    """All ACL rows matching the (scope, share_id, chain, principal, permission)
    set, ordered by depth in the chain (0 = leaf, len-1 = root)."""
    placeholders = ",".join(["?"] * len(chain))

    principal_clauses = ["(principal_type = 'user' AND principal_id = ?)"]
    params: list = [str(user_id)]
    if role_name:
        principal_clauses.append("(principal_type = 'share_role' AND principal_id = ?)")
        params.append(role_name)
    principal_filter = "(" + " OR ".join(principal_clauses) + ")"

    # SQLite doesn't like NULL = NULL, branch on share_id
    if scope == "share":
        share_clause = "scope = 'share' AND share_id = ?"
        share_params = [share_id]
    else:
        share_clause = "scope = 'personal' AND share_id IS NULL"
        share_params = []

    sql = f"""
        SELECT target_path, permission, mode, propagate
        FROM acl
        WHERE {share_clause}
          AND target_path IN ({placeholders})
          AND permission = ?
          AND {principal_filter}
    """
    args = (*share_params, *chain, permission, *params)
    async with db.execute(sql, args) as cur:
        rows = [dict(r) for r in await cur.fetchall()]

    # attach depth by chain index
    depth_of = {p: i for i, p in enumerate(chain)}
    for r in rows:
        r["depth"] = depth_of[r["target_path"]]
    return rows


async def _evaluate_acl(
    db, space: Space, rel_path: str, action: str, user_id: int,
) -> bool | None:
    """Return True (allow), False (deny), or None (no ACL — fall back to role)."""
    chain = _path_chain(rel_path)
    role = space.user_role

    rows = await _fetch_acl_chain(
        db,
        scope=space.kind, share_id=space.share_id,
        chain=chain, permission=action,
        user_id=user_id, role_name=role,
    )
    if not rows:
        return None

    # group by depth; on each level check applicability and deny>allow
    by_depth: dict[int, list[dict]] = {}
    for r in rows:
        by_depth.setdefault(r["depth"], []).append(r)

    for depth in sorted(by_depth.keys()):
        # depth==0 means explicit on the target itself, propagate doesn't matter.
        applicable = [
            r for r in by_depth[depth]
            if depth == 0 or r["propagate"]
        ]
        if not applicable:
            continue
        if any(r["mode"] == "deny" for r in applicable):
            return False
        if any(r["mode"] == "allow" for r in applicable):
            return True

    return None  # entries existed but none applicable (e.g. all non-propagating at depth>0)


async def check(
    db, *, user: UserCtx, space: Space, rel_path: str, action: str,
) -> bool:
    """Boolean access decision — same algorithm as require()."""
    # Personal space: owner only (cross-user sharing on personal scope not exposed in API).
    if space.kind == "personal":
        return user.id == space.owner_user_id

    # Share space:
    if user.id == space.owner_user_id:
        return True
    if space.user_role is None:
        return False

    decision = await _evaluate_acl(db, space, rel_path, action, user.id)
    if decision is not None:
        return decision

    # Fallback: role's default permissions.
    role_perms = await get_share_role_perms(db, space.user_role)
    return action in role_perms


async def require(
    db, *, user: UserCtx, space: Space, rel_path: str, action: str,
) -> None:
    if not await check(db, user=user, space=space, rel_path=rel_path, action=action):
        raise HTTPException(403, f"No '{action}' on this path")


# ── FastAPI deps for SYSTEM perms ─────────────────────────────────────────────

def require_system_perm(perm: Perm | str):
    perm_code = str(perm)

    async def _dep(user: UserCtx = Depends(require_auth), db=Depends(get_db)) -> UserCtx:
        if not await has_system_perm(db, user.id, perm_code):
            raise HTTPException(403, f"Missing permission: {perm_code}")
        return user

    return _dep

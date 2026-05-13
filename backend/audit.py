"""Audit log: запись событий + просмотр/выгрузка для администратора."""

from __future__ import annotations

import csv
import io
import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from auth import UserCtx, _system_guard, require_auth
from database import get_db

logger = logging.getLogger(__name__)


# ── public log helper ─────────────────────────────────────────────────────────

async def log(
    db,
    *,
    request: Request | None = None,
    user=None,
    action: str,
    target_kind: str | None = None,
    target_id: int | str | None = None,
    target_path: str | None = None,
    share_id: int | None = None,
    result: str = "ok",
    details: dict | None = None,
) -> None:
    """Append a row to audit_log. Never raises — audit failures must never
    break the actual operation."""
    try:
        ip = request.client.host if request and request.client else None
        ua = request.headers.get("user-agent") if request else None
        await db.execute(
            """
            INSERT INTO audit_log
                (user_id, username, ip, user_agent, action,
                 target_kind, target_id, target_path, share_id,
                 result, details_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                getattr(user, "id", None),
                getattr(user, "username", None),
                ip,
                ua,
                action,
                target_kind,
                str(target_id) if target_id is not None else None,
                target_path,
                share_id,
                result,
                json.dumps(details, ensure_ascii=False) if details else None,
            ),
        )
        await db.commit()
    except Exception as exc:  # never propagate
        logger.warning("audit.log failed: %s", exc)


# ── router ────────────────────────────────────────────────────────────────────

router = APIRouter(
    prefix="/api/audit",
    tags=["audit"],
    dependencies=[Depends(require_auth)],
)


def _build_filter(
    user_id: int | None,
    username: str | None,
    action: str | None,
    result: str | None,
    share_id: int | None,
    from_ts: float | None,
    to_ts: float | None,
):
    where = []
    params: list = []
    if user_id is not None:
        where.append("user_id = ?")
        params.append(user_id)
    if username:
        where.append("username LIKE ?")
        params.append(f"%{username}%")
    if action:
        where.append("action LIKE ?")
        params.append(f"{action}%")
    if result in ("ok", "fail"):
        where.append("result = ?")
        params.append(result)
    if share_id is not None:
        where.append("share_id = ?")
        params.append(share_id)
    if from_ts is not None:
        where.append("ts >= ?")
        params.append(from_ts)
    if to_ts is not None:
        where.append("ts <= ?")
        params.append(to_ts)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    return clause, params


@router.get("")
async def list_audit(
    user: UserCtx = Depends(_system_guard("audit:read")),
    user_id: int | None = None,
    username: str | None = None,
    action: str | None = None,
    result: str | None = None,
    share_id: int | None = None,
    from_ts: float | None = None,
    to_ts: float | None = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db=Depends(get_db),
):
    clause, params = _build_filter(user_id, username, action, result, share_id, from_ts, to_ts)
    sql = f"""
        SELECT id, ts, user_id, username, ip, user_agent,
               action, target_kind, target_id, target_path,
               share_id, result, details_json
        FROM audit_log {clause}
        ORDER BY ts DESC, id DESC
        LIMIT ? OFFSET ?
    """
    async with db.execute(sql, (*params, limit, offset)) as cur:
        rows = [dict(r) for r in await cur.fetchall()]

    # Decode details_json for the UI
    for r in rows:
        if r["details_json"]:
            try:
                r["details"] = json.loads(r["details_json"])
            except Exception:
                r["details"] = None
        else:
            r["details"] = None
        del r["details_json"]

    async with db.execute(f"SELECT COUNT(*) AS c FROM audit_log {clause}", params) as cur:
        total = (await cur.fetchone())["c"]

    return {"total": total, "limit": limit, "offset": offset, "rows": rows}


@router.get("/export")
async def export_audit(
    user: UserCtx = Depends(_system_guard("audit:export")),
    user_id: int | None = None,
    username: str | None = None,
    action: str | None = None,
    result: str | None = None,
    share_id: int | None = None,
    from_ts: float | None = None,
    to_ts: float | None = None,
    format: str = Query("csv", pattern="^(csv|json)$"),
    db=Depends(get_db),
):
    clause, params = _build_filter(user_id, username, action, result, share_id, from_ts, to_ts)
    sql = f"""
        SELECT id, ts, user_id, username, ip, user_agent,
               action, target_kind, target_id, target_path,
               share_id, result, details_json
        FROM audit_log {clause}
        ORDER BY ts DESC, id DESC
    """

    async with db.execute(sql, params) as cur:
        rows = await cur.fetchall()

    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        cols = [
            "id", "ts", "user_id", "username", "ip", "user_agent",
            "action", "target_kind", "target_id", "target_path",
            "share_id", "result", "details",
        ]
        w.writerow(cols)
        for row in rows:
            w.writerow([
                row["details_json"] if c == "details" else row[c]
                for c in cols
            ])
        return StreamingResponse(
            iter([buf.getvalue().encode("utf-8")]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="audit.csv"'},
        )

    out = []
    for row in rows:
        d = dict(row)
        if d["details_json"]:
            try:
                d["details"] = json.loads(d["details_json"])
            except Exception:
                d["details"] = None
        else:
            d["details"] = None
        del d["details_json"]
        out.append(d)
    return StreamingResponse(
        iter([json.dumps(out, ensure_ascii=False).encode("utf-8")]),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="audit.json"'},
    )

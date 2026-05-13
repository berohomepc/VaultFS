import logging
import re
import secrets
import string
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated, NamedTuple

import bcrypt
import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel

from config import settings
from database import get_db
from limiter import limiter

_logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])
bearer = HTTPBearer()

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_\-]{3,32}$")

# ── password policy ───────────────────────────────────────────────────────────

MIN_PASSWORD_LEN = 10
PASSWORD_CLASSES_REQUIRED = 3  # of {upper, lower, digit, special}

# Top-N common passwords (subset). Stored lowercase, no spaces.
COMMON_PASSWORDS = {
    "password", "password1", "password123", "passw0rd", "qwerty", "qwerty123",
    "12345678", "123456789", "1234567890", "111111", "1q2w3e4r", "abc12345",
    "iloveyou", "letmein", "welcome1", "admin123", "administrator", "monkey",
    "dragon", "master", "shadow", "trustno1", "superman", "batman", "test1234",
    "p@ssword", "p@ssw0rd", "asdf1234", "qazwsx12", "changeme", "default123",
}


def _check_password_strength(password: str, username: str) -> None:
    """Raise HTTPException(400) if password fails policy."""
    if len(password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"Password must be at least {MIN_PASSWORD_LEN} characters")

    classes = 0
    if any(c.isupper() for c in password): classes += 1
    if any(c.islower() for c in password): classes += 1
    if any(c.isdigit() for c in password): classes += 1
    if any(c in string.punctuation for c in password): classes += 1
    if classes < PASSWORD_CLASSES_REQUIRED:
        raise HTTPException(
            400,
            f"Password must contain characters from at least {PASSWORD_CLASSES_REQUIRED} of: "
            "uppercase, lowercase, digit, special",
        )

    if password.lower() == username.lower():
        raise HTTPException(400, "Password must not match the username")

    if password.lower() in COMMON_PASSWORDS:
        raise HTTPException(400, "Password is too common — pick a less obvious one")


# ── lockout policy ────────────────────────────────────────────────────────────

LOCKOUT_MAX_FAILS  = 5
LOCKOUT_WINDOW_SEC = 15 * 60   # rolling window
LOCKOUT_DURATION   = 15 * 60   # how long the account stays locked after triggering


# ── recovery codes ────────────────────────────────────────────────────────────

RECOVERY_CODE_COUNT = 8
RECOVERY_CODE_ALPHABET = string.ascii_uppercase + string.digits


def _gen_recovery_code() -> str:
    """8-char base32-ish code rendered as XXXX-XXXX for readability."""
    raw = "".join(secrets.choice(RECOVERY_CODE_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def _normalize_recovery_code(s: str) -> str:
    return "".join(c for c in s.upper() if c in RECOVERY_CODE_ALPHABET)


_RECOVERY_CODE_RE = re.compile(r"^[A-Z0-9]{4}-?[A-Z0-9]{4}$", re.IGNORECASE)


# ── user context ──────────────────────────────────────────────────────────────

class UserCtx(NamedTuple):
    id: int
    username: str


# ── models ────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    registration_key: str


class LoginResponse(BaseModel):
    otp_required: bool = False
    temp_token: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class OTPVerifyRequest(BaseModel):
    temp_token: str
    code: str


class OTPEnableRequest(BaseModel):
    secret: str
    code: str


class OTPDisableRequest(BaseModel):
    code: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


# ── token helpers ─────────────────────────────────────────────────────────────

def _make_token(sub: str, uid: int, kind: str, expires: timedelta, jti: str | None = None) -> str:
    payload = {
        "sub": sub,
        "uid": uid,
        "kind": kind,
        "exp": datetime.now(timezone.utc) + expires,
    }
    if jti is not None:
        payload["jti"] = jti
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def _decode_token(token: str, expected_kind: str) -> dict:
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if payload.get("kind") != expected_kind:
        raise HTTPException(status_code=401, detail="Wrong token type")
    return payload


async def _create_refresh_session(db, request: Request | None, user_id: int) -> str:
    """Insert a fresh refresh_sessions row and return its jti."""
    jti = secrets.token_hex(16)
    ip = request.client.host if request and request.client else None
    ua = request.headers.get("user-agent") if request else None
    await db.execute(
        "INSERT INTO refresh_sessions(jti, user_id, ip, user_agent) VALUES(?,?,?,?)",
        (jti, user_id, ip, ua),
    )
    await db.commit()
    return jti


async def _revoke_session(db, jti: str) -> None:
    await db.execute(
        "UPDATE refresh_sessions SET revoked_at = unixepoch('subsec') WHERE jti = ? AND revoked_at IS NULL",
        (jti,),
    )
    await db.commit()


async def _revoke_all_user_sessions(db, user_id: int, *, except_jti: str | None = None) -> int:
    if except_jti is None:
        cur = await db.execute(
            "UPDATE refresh_sessions SET revoked_at = unixepoch('subsec') "
            "WHERE user_id = ? AND revoked_at IS NULL",
            (user_id,),
        )
    else:
        cur = await db.execute(
            "UPDATE refresh_sessions SET revoked_at = unixepoch('subsec') "
            "WHERE user_id = ? AND revoked_at IS NULL AND jti != ?",
            (user_id, except_jti),
        )
    await db.commit()
    return cur.rowcount


async def _session_active(db, jti: str) -> dict | None:
    async with db.execute(
        "SELECT jti, user_id, revoked_at FROM refresh_sessions WHERE jti = ?",
        (jti,),
    ) as cur:
        row = await cur.fetchone()
    if not row or row["revoked_at"] is not None:
        return None
    return dict(row)


async def _full_tokens(
    db,
    request: Request | None,
    username: str,
    uid: int,
) -> LoginResponse:
    jti = await _create_refresh_session(db, request, uid)
    return LoginResponse(
        access_token=_make_token(
            username, uid, "access",
            timedelta(minutes=settings.jwt_access_expire_minutes),
        ),
        refresh_token=_make_token(
            username, uid, "refresh",
            timedelta(days=settings.jwt_refresh_expire_days),
            jti=jti,
        ),
    )


# ── lockout helpers ───────────────────────────────────────────────────────────

async def _is_locked(db, user_id: int) -> float | None:
    """Return locked_until timestamp if currently locked, else None."""
    async with db.execute(
        "SELECT locked_until FROM failed_logins WHERE user_id = ?",
        (user_id,),
    ) as cur:
        row = await cur.fetchone()
    if not row or not row["locked_until"]:
        return None
    if row["locked_until"] > time.time():
        return row["locked_until"]
    return None


async def _record_login_failure(db, user_id: int) -> None:
    now = time.time()
    async with db.execute(
        "SELECT fail_count, first_fail_at FROM failed_logins WHERE user_id = ?",
        (user_id,),
    ) as cur:
        row = await cur.fetchone()

    if not row:
        await db.execute(
            "INSERT INTO failed_logins(user_id, fail_count, first_fail_at) VALUES(?, 1, ?)",
            (user_id, now),
        )
    else:
        # Reset window if first failure was too long ago
        if row["first_fail_at"] and now - row["first_fail_at"] > LOCKOUT_WINDOW_SEC:
            await db.execute(
                "UPDATE failed_logins SET fail_count = 1, first_fail_at = ?, locked_until = NULL WHERE user_id = ?",
                (now, user_id),
            )
        else:
            new_count = row["fail_count"] + 1
            if new_count >= LOCKOUT_MAX_FAILS:
                await db.execute(
                    "UPDATE failed_logins SET fail_count = ?, locked_until = ? WHERE user_id = ?",
                    (new_count, now + LOCKOUT_DURATION, user_id),
                )
            else:
                await db.execute(
                    "UPDATE failed_logins SET fail_count = ? WHERE user_id = ?",
                    (new_count, user_id),
                )
    await db.commit()


async def _clear_login_failures(db, user_id: int) -> None:
    await db.execute("DELETE FROM failed_logins WHERE user_id = ?", (user_id,))
    await db.commit()


# ── dependency ────────────────────────────────────────────────────────────────

async def require_auth(
    creds: Annotated[HTTPAuthorizationCredentials, Depends(bearer)],
) -> UserCtx:
    payload = _decode_token(creds.credentials, "access")
    return UserCtx(id=payload["uid"], username=payload["sub"])


CurrentUser = Annotated[UserCtx, Depends(require_auth)]


def _system_guard(perm_code: str):
    """Local FastAPI dependency factory that enforces a system permission.

    Lazy-imports `permissions` to avoid a circular import (permissions.py
    pulls UserCtx/require_auth from this module).
    """
    async def _dep(user: UserCtx = Depends(require_auth), db=Depends(get_db)) -> UserCtx:
        from permissions import has_system_perm
        if not await has_system_perm(db, user.id, perm_code):
            raise HTTPException(403, f"Missing permission: {perm_code}")
        return user

    return _dep


# ── DB helpers ────────────────────────────────────────────────────────────────

async def _get_user(db, username: str):
    async with db.execute(
        "SELECT id, username, password_hash, otp_secret FROM users WHERE username = ?",
        (username,),
    ) as cur:
        return await cur.fetchone()


async def _get_user_by_id(db, uid: int):
    async with db.execute(
        "SELECT id, username, otp_secret FROM users WHERE id = ?", (uid,)
    ) as cur:
        return await cur.fetchone()


async def _get_config(db, key: str) -> str | None:
    async with db.execute("SELECT value FROM config WHERE key = ?", (key,)) as cur:
        row = await cur.fetchone()
    return row["value"] if row else None


_ADMIN_PW_ALPHABET = string.ascii_letters + string.digits + "!@#$%^&*-_=+"


def _generate_admin_password(length: int = 20) -> str:
    while True:
        pw = "".join(secrets.choice(_ADMIN_PW_ALPHABET) for _ in range(length))
        if (
            any(c.isupper() for c in pw)
            and any(c.islower() for c in pw)
            and any(c.isdigit() for c in pw)
            and any(c in string.punctuation for c in pw)
        ):
            return pw


async def _pick_admin_username(db) -> str:
    base = "admin"
    async with db.execute("SELECT 1 FROM users WHERE username = ?", (base,)) as cur:
        if not await cur.fetchone():
            return base
    while True:
        candidate = f"{base}-{secrets.token_hex(2)}"
        async with db.execute("SELECT 1 FROM users WHERE username = ?", (candidate,)) as cur:
            if not await cur.fetchone():
                return candidate


def _print_admin_banner(username: str, password: str) -> None:
    line = "=" * 72
    msg = (
        f"\n{line}\n"
        f"  VaultFS — initial admin account created (shown ONCE, save it now)\n"
        f"{line}\n"
        f"   login:    {username}\n"
        f"   password: {password}\n"
        f"{line}\n"
        f"  The password is NOT stored anywhere in plaintext. If you lose it,\n"
        f"  delete backend/data/index.db and re-run install.sh to start over.\n"
        f"{line}\n"
    )
    print(msg, flush=True)
    _logger.warning("Initial admin created: %s", username)


async def seed_admin(db) -> None:
    """First-run bootstrap: if no admin exists, generate one and print credentials.

    Idempotent on subsequent runs — does nothing once an admin is present.
    """
    async with db.execute(
        """
        SELECT 1
        FROM user_roles ur
        JOIN roles r ON r.id = ur.role_id
        WHERE r.name = 'admin' AND r.scope = 'system'
        LIMIT 1
        """
    ) as cur:
        if await cur.fetchone():
            return

    username = await _pick_admin_username(db)
    password = _generate_admin_password()
    h = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    await db.execute(
        "INSERT INTO users(username, password_hash, created_at) VALUES(?,?,?)",
        (username, h, time.time()),
    )
    await db.commit()

    async with db.execute("SELECT id FROM users WHERE username = ?", (username,)) as cur:
        row = await cur.fetchone()

    await db.execute(
        """
        INSERT OR IGNORE INTO user_roles(user_id, role_id)
        SELECT ?, r.id FROM roles r WHERE r.name = 'admin' AND r.scope = 'system'
        """,
        (row["id"],),
    )
    await db.commit()

    _print_admin_banner(username, password)


# ── routes ────────────────────────────────────────────────────────────────────

@router.post("/login", response_model=LoginResponse)
@limiter.limit("10/minute")
async def login(request: Request, body: LoginRequest, db=Depends(get_db)):
    import audit
    user = await _get_user(db, body.username)

    # Lockout check is per known user; unknown usernames just get generic 401 (no enumeration)
    if user:
        locked_until = await _is_locked(db, user["id"])
        if locked_until:
            await audit.log(
                db, request=request, user=UserCtx(id=user["id"], username=user["username"]),
                action="auth.login", result="fail",
                details={"reason": "locked", "locked_until": locked_until},
            )
            raise HTTPException(
                status_code=423,
                detail=f"Account locked until {datetime.fromtimestamp(locked_until, tz=timezone.utc).isoformat()}",
            )

    if not user or not bcrypt.checkpw(body.password.encode(), user["password_hash"].encode()):
        if user:
            await _record_login_failure(db, user["id"])
        await audit.log(
            db, request=request, action="auth.login", result="fail",
            details={"username": body.username},
        )
        raise HTTPException(status_code=401, detail="Invalid credentials")

    user_ctx = UserCtx(id=user["id"], username=user["username"])
    await _clear_login_failures(db, user["id"])

    if user["otp_secret"]:
        temp = _make_token(user["username"], user["id"], "otp_pending", timedelta(minutes=5))
        await audit.log(
            db, request=request, user=user_ctx,
            action="auth.login", result="ok",
            details={"otp_pending": True},
        )
        return LoginResponse(otp_required=True, temp_token=temp)

    await audit.log(db, request=request, user=user_ctx, action="auth.login", result="ok")
    return await _full_tokens(db, request, user["username"], user["id"])


@router.post("/register", response_model=LoginResponse)
@limiter.limit("5/minute")
async def register(request: Request, body: RegisterRequest, db=Depends(get_db)):
    stored_key = await _get_config(db, "registration_key")
    if not stored_key:
        raise HTTPException(403, "Registration is disabled — ask the admin for a registration key")
    if not secrets.compare_digest(body.registration_key.strip(), stored_key):
        raise HTTPException(403, "Invalid registration key")

    # M-5: strict username validation
    if not USERNAME_RE.match(body.username):
        raise HTTPException(400, "Username may only contain letters, digits, _ and - (3–32 chars)")
    _check_password_strength(body.password, body.username)

    existing = await _get_user(db, body.username)
    if existing:
        raise HTTPException(409, "Username already taken")

    h = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()
    await db.execute(
        "INSERT INTO users(username, password_hash, created_at) VALUES(?,?,?)",
        (body.username, h, time.time()),
    )
    await db.commit()
    user = await _get_user(db, body.username)

    # Assign default `user` role.
    await db.execute(
        """
        INSERT OR IGNORE INTO user_roles(user_id, role_id)
        SELECT ?, r.id FROM roles r WHERE r.name = 'user' AND r.scope = 'system'
        """,
        (user["id"],),
    )
    await db.commit()

    import audit
    await audit.log(
        db, request=request, user=UserCtx(id=user["id"], username=user["username"]),
        action="auth.register", target_kind="user", target_id=user["id"],
    )

    return await _full_tokens(db, request, user["username"], user["id"])


async def _consume_recovery_code(db, user_id: int, raw_code: str) -> bool:
    """If `raw_code` matches an unused recovery code for this user, mark it used and return True."""
    normalized = _normalize_recovery_code(raw_code)
    if len(normalized) != 8:
        return False
    formatted = f"{normalized[:4]}-{normalized[4:]}"

    async with db.execute(
        "SELECT id, code_hash FROM recovery_codes WHERE user_id = ? AND used_at IS NULL",
        (user_id,),
    ) as cur:
        rows = await cur.fetchall()
    for row in rows:
        if bcrypt.checkpw(formatted.encode(), row["code_hash"].encode()):
            await db.execute(
                "UPDATE recovery_codes SET used_at = unixepoch('subsec') WHERE id = ?",
                (row["id"],),
            )
            await db.commit()
            return True
    return False


@router.post("/otp/verify", response_model=LoginResponse)
@limiter.limit("5/minute")
async def otp_verify(request: Request, body: OTPVerifyRequest, db=Depends(get_db)):
    import audit
    payload = _decode_token(body.temp_token, "otp_pending")
    user = await _get_user_by_id(db, payload["uid"])
    if not user or not user["otp_secret"]:
        raise HTTPException(401, "OTP not configured for this account")
    user_ctx = UserCtx(id=user["id"], username=user["username"])

    code = body.code.strip()
    used_recovery = False

    if _RECOVERY_CODE_RE.match(code):
        # Looks like a recovery code (XXXX-XXXX or XXXXXXXX).
        used_recovery = await _consume_recovery_code(db, user["id"], code)
        if not used_recovery:
            await audit.log(
                db, request=request, user=user_ctx, action="auth.otp_verify",
                result="fail", details={"method": "recovery"},
            )
            raise HTTPException(401, "Invalid recovery code")
    else:
        if not pyotp.TOTP(user["otp_secret"]).verify(code, valid_window=1):
            await audit.log(
                db, request=request, user=user_ctx, action="auth.otp_verify",
                result="fail", details={"method": "totp"},
            )
            raise HTTPException(status_code=401, detail="Invalid OTP code")

    await audit.log(
        db, request=request, user=user_ctx, action="auth.otp_verify",
        result="ok", details={"method": "recovery" if used_recovery else "totp"},
    )
    return await _full_tokens(db, request, user["username"], user["id"])


@router.post("/refresh", response_model=LoginResponse)
@limiter.limit("20/minute")
async def refresh(request: Request, body: RefreshRequest, db=Depends(get_db)):
    p = _decode_token(body.refresh_token, "refresh")
    jti = p.get("jti")
    if not jti:
        raise HTTPException(401, "Refresh token has no session id — please re-login")

    sess = await _session_active(db, jti)
    if not sess or sess["user_id"] != p["uid"]:
        raise HTTPException(401, "Refresh session revoked or invalid")

    # Rotation: revoke this jti, issue a fresh pair
    await _revoke_session(db, jti)
    return await _full_tokens(db, request, p["sub"], p["uid"])


@router.post("/logout")
async def logout(request: Request, body: RefreshRequest, db=Depends(get_db)):
    """Revoke the refresh session of the supplied refresh token."""
    import audit
    try:
        p = _decode_token(body.refresh_token, "refresh")
    except HTTPException:
        return {"ok": True}  # idempotent
    jti = p.get("jti")
    if jti:
        await _revoke_session(db, jti)
    await audit.log(
        db, request=request,
        user=UserCtx(id=p["uid"], username=p["sub"]),
        action="auth.logout",
    )
    return {"ok": True}


@router.get("/sessions")
async def list_sessions(user: CurrentUser, db=Depends(get_db)):
    async with db.execute(
        """
        SELECT jti, ip, user_agent, created_at, last_used_at
        FROM refresh_sessions
        WHERE user_id = ? AND revoked_at IS NULL
        ORDER BY last_used_at DESC
        """,
        (user.id,),
    ) as cur:
        return [dict(r) for r in await cur.fetchall()]


@router.delete("/sessions/{jti}")
async def revoke_one_session(request: Request, jti: str, user: CurrentUser, db=Depends(get_db)):
    import audit
    async with db.execute(
        "SELECT user_id FROM refresh_sessions WHERE jti = ?", (jti,)
    ) as cur:
        row = await cur.fetchone()
    if not row or row["user_id"] != user.id:
        raise HTTPException(404, "Session not found")
    await _revoke_session(db, jti)
    await audit.log(
        db, request=request, user=user, action="auth.session_revoked",
        target_kind="session", target_id=jti,
    )
    return {"ok": True}


@router.delete("/sessions")
async def revoke_all_sessions(request: Request, user: CurrentUser, db=Depends(get_db)):
    import audit
    n = await _revoke_all_user_sessions(db, user.id)
    await audit.log(
        db, request=request, user=user, action="auth.sessions_revoked_all",
        details={"count": n},
    )
    return {"revoked": n}


@router.get("/me")
async def me(user: CurrentUser, db=Depends(get_db)):
    from permissions import has_system_perm, Perm
    return {
        "username": user.username,
        "id": user.id,
        "is_admin": await has_system_perm(db, user.id, Perm.USERS_MANAGE),
    }


# ── OTP management (per-user) ─────────────────────────────────────────────────

@router.get("/otp/status")
async def otp_status(user: CurrentUser, db=Depends(get_db)):
    row = await _get_user_by_id(db, user.id)
    return {"enabled": bool(row and row["otp_secret"])}


@router.post("/otp/setup")
async def otp_setup(user: CurrentUser):
    secret = pyotp.random_base32()
    uri = pyotp.TOTP(secret).provisioning_uri(
        name=user.username,  # M-9: use actual user's name, not admin_username
        issuer_name="VaultFS",
    )
    return {"secret": secret, "uri": uri}


async def _generate_recovery_codes(db, user_id: int) -> list[str]:
    """Replace any existing recovery codes with a fresh batch. Returns plaintext codes."""
    codes = [_gen_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
    await db.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
    for c in codes:
        h = bcrypt.hashpw(c.encode(), bcrypt.gensalt()).decode()
        await db.execute(
            "INSERT INTO recovery_codes(user_id, code_hash) VALUES(?, ?)",
            (user_id, h),
        )
    await db.commit()
    return codes


@router.post("/otp/enable")
async def otp_enable(request: Request, body: OTPEnableRequest, user: CurrentUser, db=Depends(get_db)):
    import audit
    if not pyotp.TOTP(body.secret).verify(body.code, valid_window=1):
        raise HTTPException(401, "Invalid OTP code")
    await db.execute(
        "UPDATE users SET otp_secret = ? WHERE id = ?", (body.secret, user.id)
    )
    await db.commit()
    codes = await _generate_recovery_codes(db, user.id)
    await audit.log(db, request=request, user=user, action="auth.otp_enabled")
    return {"enabled": True, "recovery_codes": codes}


@router.get("/otp/recovery_codes")
async def recovery_codes_status(user: CurrentUser, db=Depends(get_db)):
    async with db.execute(
        "SELECT COUNT(*) AS total, "
        "       SUM(CASE WHEN used_at IS NULL THEN 1 ELSE 0 END) AS remaining "
        "FROM recovery_codes WHERE user_id = ?",
        (user.id,),
    ) as cur:
        row = await cur.fetchone()
    return {"total": row["total"] or 0, "remaining": row["remaining"] or 0}


@router.post("/otp/recovery_codes/regenerate")
async def regenerate_recovery_codes(request: Request, user: CurrentUser, db=Depends(get_db)):
    import audit
    row = await _get_user_by_id(db, user.id)
    if not row or not row["otp_secret"]:
        raise HTTPException(400, "Enable 2FA first")
    codes = await _generate_recovery_codes(db, user.id)
    await audit.log(db, request=request, user=user, action="auth.recovery_codes_regenerated")
    return {"recovery_codes": codes}


@router.post("/otp/disable")
async def otp_disable(request: Request, body: OTPDisableRequest, user: CurrentUser, db=Depends(get_db)):
    import audit
    row = await _get_user_by_id(db, user.id)
    if not row or not row["otp_secret"]:
        raise HTTPException(400, "OTP is not enabled for this account")
    if not pyotp.TOTP(row["otp_secret"]).verify(body.code, valid_window=1):
        raise HTTPException(401, "Invalid OTP code")
    await db.execute("UPDATE users SET otp_secret = NULL WHERE id = ?", (user.id,))
    await db.commit()
    await audit.log(db, request=request, user=user, action="auth.otp_disabled")
    return {"enabled": False}


# ── password change ───────────────────────────────────────────────────────────

@router.post("/password")
async def change_password(request: Request, body: ChangePasswordRequest, user: CurrentUser, db=Depends(get_db)):
    import audit
    async with db.execute(
        "SELECT password_hash FROM users WHERE id = ?", (user.id,)
    ) as cur:
        row = await cur.fetchone()

    if not row or not bcrypt.checkpw(body.current_password.encode(), row["password_hash"].encode()):
        await audit.log(db, request=request, user=user, action="auth.password_change", result="fail")
        raise HTTPException(401, "Current password is incorrect")
    _check_password_strength(body.new_password, user.username)

    new_hash = bcrypt.hashpw(body.new_password.encode(), bcrypt.gensalt()).decode()
    await db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user.id))
    await db.commit()

    # Invalidate all other refresh sessions — only the current device stays logged in.
    revoked = await _revoke_all_user_sessions(db, user.id)
    await audit.log(
        db, request=request, user=user, action="auth.password_change",
        details={"sessions_revoked": revoked},
    )
    return {"ok": True, "sessions_revoked": revoked}


# ── registration key management (admin) ──────────────────────────────────────

@router.get("/admin/rkey")
async def get_rkey(
    user: UserCtx = Depends(_system_guard("registration:manage")),
    db=Depends(get_db),
):
    key = await _get_config(db, "registration_key")
    return {"key": key, "enabled": key is not None}


@router.post("/admin/rkey")
async def rotate_rkey(
    request: Request,
    user: UserCtx = Depends(_system_guard("registration:manage")),
    db=Depends(get_db),
):
    import audit
    key = secrets.token_urlsafe(18)
    await db.execute(
        "INSERT OR REPLACE INTO config(key, value) VALUES('registration_key', ?)", (key,)
    )
    await db.commit()
    await audit.log(db, request=request, user=user, action="admin.rkey_rotated")
    return {"key": key, "enabled": True}


@router.delete("/admin/rkey")
async def disable_rkey(
    request: Request,
    user: UserCtx = Depends(_system_guard("registration:manage")),
    db=Depends(get_db),
):
    import audit
    await db.execute("DELETE FROM config WHERE key = 'registration_key'")
    await db.commit()
    await audit.log(db, request=request, user=user, action="admin.rkey_disabled")
    return {"enabled": False}


# ── user management (admin) ───────────────────────────────────────────────────

@router.get("/users")
async def list_users(
    user: UserCtx = Depends(_system_guard("users:manage")),
    db=Depends(get_db),
):
    async with db.execute(
        """
        SELECT u.id, u.username, u.created_at,
               GROUP_CONCAT(r.name, ',') AS roles
        FROM users u
        LEFT JOIN user_roles ur ON ur.user_id = u.id
        LEFT JOIN roles r       ON r.id = ur.role_id AND r.scope = 'system'
        GROUP BY u.id
        ORDER BY u.created_at
        """
    ) as cur:
        rows = []
        for r in await cur.fetchall():
            d = dict(r)
            d["roles"] = d["roles"].split(",") if d["roles"] else []
            rows.append(d)
    return rows


@router.delete("/users/{uid}")
async def delete_user(
    request: Request,
    uid: int,
    user: UserCtx = Depends(_system_guard("users:manage")),
    db=Depends(get_db),
):
    import audit
    if uid == user.id:
        raise HTTPException(400, "Cannot delete yourself")
    async with db.execute("SELECT username FROM users WHERE id = ?", (uid,)) as cur:
        row = await cur.fetchone()
    await db.execute("DELETE FROM users WHERE id = ?", (uid,))
    await db.commit()
    await audit.log(
        db, request=request, user=user, action="admin.user_deleted",
        target_kind="user", target_id=uid,
        details={"deleted_username": row["username"] if row else None},
    )
    return {"ok": True}

"""refresh sessions, recovery codes, failed logins

Revision ID: 0005_sessions_security
Revises: 0004_audit
Create Date: 2026-05-12
"""
from alembic import op


revision = "0005_sessions_security"
down_revision = "0004_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS refresh_sessions (
            jti           TEXT    PRIMARY KEY,
            user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            ip            TEXT,
            user_agent    TEXT,
            created_at    REAL    NOT NULL DEFAULT (unixepoch('subsec')),
            last_used_at  REAL    NOT NULL DEFAULT (unixepoch('subsec')),
            revoked_at    REAL  -- NULL = active
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_refresh_user ON refresh_sessions(user_id)")

    op.execute("""
        CREATE TABLE IF NOT EXISTS recovery_codes (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            code_hash  TEXT    NOT NULL,
            created_at REAL    NOT NULL DEFAULT (unixepoch('subsec')),
            used_at    REAL
        )
    """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_recovery_user "
        "ON recovery_codes(user_id, used_at)"
    )

    op.execute("""
        CREATE TABLE IF NOT EXISTS failed_logins (
            user_id       INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            fail_count    INTEGER NOT NULL DEFAULT 0,
            first_fail_at REAL,
            locked_until  REAL
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS failed_logins")
    op.execute("DROP INDEX IF EXISTS idx_recovery_user")
    op.execute("DROP TABLE IF EXISTS recovery_codes")
    op.execute("DROP INDEX IF EXISTS idx_refresh_user")
    op.execute("DROP TABLE IF EXISTS refresh_sessions")

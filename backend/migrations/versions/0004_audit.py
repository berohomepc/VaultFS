"""audit log

Revision ID: 0004_audit
Revises: 0003_acl
Create Date: 2026-05-12
"""
from alembic import op


revision = "0004_audit"
down_revision = "0003_acl"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            ts           REAL    NOT NULL DEFAULT (unixepoch('subsec')),
            user_id      INTEGER REFERENCES users(id)  ON DELETE SET NULL,
            username     TEXT,                       -- snapshot, survives user deletion
            ip           TEXT,
            user_agent   TEXT,
            action       TEXT    NOT NULL,           -- 'auth.login', 'files.upload', ...
            target_kind  TEXT,                       -- 'user' | 'file' | 'share' | 'acl' | ...
            target_id    TEXT,
            target_path  TEXT,
            share_id     INTEGER REFERENCES shares(id) ON DELETE SET NULL,
            result       TEXT    NOT NULL DEFAULT 'ok',  -- 'ok' | 'fail'
            details_json TEXT,
            CHECK (result IN ('ok','fail'))
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts        ON audit_log(ts DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_user_ts   ON audit_log(user_id, ts DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_audit_action_ts ON audit_log(action, ts DESC)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_audit_action_ts")
    op.execute("DROP INDEX IF EXISTS idx_audit_user_ts")
    op.execute("DROP INDEX IF EXISTS idx_audit_ts")
    op.execute("DROP TABLE IF EXISTS audit_log")

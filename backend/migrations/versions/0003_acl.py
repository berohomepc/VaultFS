"""acl per-node entries

Revision ID: 0003_acl
Revises: 0002_rbac_core
Create Date: 2026-05-12
"""
from alembic import op


revision = "0003_acl"
down_revision = "0002_rbac_core"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS acl (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            scope           TEXT    NOT NULL,            -- 'personal' | 'share'
            share_id        INTEGER REFERENCES shares(id) ON DELETE CASCADE,
            target_path     TEXT    NOT NULL DEFAULT '', -- '' = space root
            principal_type  TEXT    NOT NULL,            -- 'user' | 'share_role'
            principal_id    TEXT    NOT NULL,            -- user.id (as text) | role name
            permission      TEXT    NOT NULL,            -- files:read | files:write | ...
            mode            TEXT    NOT NULL,            -- 'allow' | 'deny'
            propagate       INTEGER NOT NULL DEFAULT 1,  -- inherits to descendants
            created_at      REAL    NOT NULL DEFAULT (unixepoch()),
            created_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
            CHECK (scope IN ('personal','share')),
            CHECK (principal_type IN ('user','share_role')),
            CHECK (mode IN ('allow','deny'))
        )
    """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_acl_lookup "
        "ON acl(scope, share_id, target_path, permission)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_acl_principal "
        "ON acl(principal_type, principal_id)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_acl_principal")
    op.execute("DROP INDEX IF EXISTS idx_acl_lookup")
    op.execute("DROP TABLE IF EXISTS acl")

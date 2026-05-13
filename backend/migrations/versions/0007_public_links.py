"""public links

Revision ID: 0007_public_links
Revises: 0006_versions
Create Date: 2026-05-12
"""
from alembic import op


revision = "0007_public_links"
down_revision = "0006_versions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS public_links (
            token         TEXT    PRIMARY KEY,
            owner_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            scope         TEXT    NOT NULL,
            share_id      INTEGER REFERENCES shares(id) ON DELETE CASCADE,
            target_path   TEXT    NOT NULL,
            permission    TEXT    NOT NULL,
            password_hash TEXT,
            expires_at    REAL,
            max_uses      INTEGER,
            used_count    INTEGER NOT NULL DEFAULT 0,
            created_at    REAL    NOT NULL DEFAULT (unixepoch('subsec')),
            revoked_at    REAL,
            CHECK (scope IN ('personal','share')),
            CHECK (permission IN ('read','upload'))
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_links_owner ON public_links(owner_id)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_links_owner")
    op.execute("DROP TABLE IF EXISTS public_links")

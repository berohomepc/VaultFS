"""file versions

Revision ID: 0006_versions
Revises: 0005_sessions_security
Create Date: 2026-05-12
"""
from alembic import op


revision = "0006_versions"
down_revision = "0005_sessions_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS file_versions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            scope           TEXT    NOT NULL,
            share_id        INTEGER REFERENCES shares(id) ON DELETE CASCADE,
            space_owner_id  INTEGER REFERENCES users(id) ON DELETE CASCADE,
            rel_path        TEXT    NOT NULL,
            version_path    TEXT    NOT NULL,
            size            INTEGER,
            mime_type       TEXT,
            created_at      REAL    NOT NULL DEFAULT (unixepoch('subsec')),
            created_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
            CHECK (scope IN ('personal','share'))
        )
    """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_versions_lookup "
        "ON file_versions(scope, share_id, space_owner_id, rel_path, created_at DESC)"
    )
    # Default retention
    op.execute(
        "INSERT OR IGNORE INTO config(key, value) VALUES('versions_keep', '5')"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_versions_lookup")
    op.execute("DROP TABLE IF EXISTS file_versions")
    op.execute("DELETE FROM config WHERE key = 'versions_keep'")

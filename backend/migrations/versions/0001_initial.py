"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-12
"""
from alembic import op


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("PRAGMA foreign_keys=ON")

    op.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT    UNIQUE NOT NULL,
            password_hash TEXT    NOT NULL,
            otp_secret    TEXT,
            created_at    REAL    NOT NULL DEFAULT (unixepoch())
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS shares (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            invite_code TEXT    UNIQUE NOT NULL,
            name        TEXT    NOT NULL,
            created_at  REAL    NOT NULL DEFAULT (unixepoch())
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS share_members (
            share_id  INTEGER NOT NULL REFERENCES shares(id) ON DELETE CASCADE,
            user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            joined_at REAL    NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY (share_id, user_id)
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS files (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            path         TEXT    UNIQUE NOT NULL,
            name         TEXT    NOT NULL,
            parent_path  TEXT    NOT NULL,
            is_dir       BOOLEAN NOT NULL DEFAULT FALSE,
            size         INTEGER,
            mime_type    TEXT,
            created_at   REAL,
            modified_at  REAL,
            content_hash TEXT,
            indexed_at   REAL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_files_parent   ON files(parent_path)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_files_name     ON files(name)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_files_modified ON files(modified_at)")

    op.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS file_fts USING fts5(
            content,
            file_id UNINDEXED,
            tokenize='unicode61 remove_diacritics 1'
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS config (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS trash (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            share_id      INTEGER,
            name          TEXT    NOT NULL,
            original_path TEXT    NOT NULL,
            is_dir        INTEGER NOT NULL DEFAULT 0,
            size          INTEGER,
            mime_type     TEXT,
            trashed_at    REAL    NOT NULL DEFAULT (unixepoch())
        )
    """)

    # Legacy cleanup: OTP migrated from global to per-user (was config['otp_secret']).
    op.execute("DELETE FROM config WHERE key = 'otp_secret'")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS trash")
    op.execute("DROP TABLE IF EXISTS config")
    op.execute("DROP TABLE IF EXISTS file_fts")
    op.execute("DROP INDEX IF EXISTS idx_files_modified")
    op.execute("DROP INDEX IF EXISTS idx_files_name")
    op.execute("DROP INDEX IF EXISTS idx_files_parent")
    op.execute("DROP TABLE IF EXISTS files")
    op.execute("DROP TABLE IF EXISTS share_members")
    op.execute("DROP TABLE IF EXISTS shares")
    op.execute("DROP TABLE IF EXISTS users")

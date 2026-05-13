"""rbac core: roles, permissions, role_permissions, user_roles + share_members.role

Revision ID: 0002_rbac_core
Revises: 0001_initial
Create Date: 2026-05-12
"""
from alembic import op


revision = "0002_rbac_core"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── tables ────────────────────────────────────────────────────────────
    op.execute("""
        CREATE TABLE IF NOT EXISTS roles (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    UNIQUE NOT NULL,
            scope       TEXT    NOT NULL DEFAULT 'system',  -- 'system' | 'share'
            description TEXT,
            created_at  REAL    NOT NULL DEFAULT (unixepoch())
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS permissions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            code        TEXT    UNIQUE NOT NULL,
            description TEXT
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS role_permissions (
            role_id       INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
            permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
            PRIMARY KEY (role_id, permission_id)
        )
    """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS user_roles (
            user_id     INTEGER NOT NULL REFERENCES users(id)  ON DELETE CASCADE,
            role_id     INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
            assigned_at REAL    NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY (user_id, role_id)
        )
    """)

    # share_members.role: existing members keep full access ⇒ default 'editor'.
    # Owner is stored in shares.owner_id, not duplicated here.
    op.execute(
        "ALTER TABLE share_members ADD COLUMN role TEXT NOT NULL DEFAULT 'editor'"
    )

    # ── seed permissions ──────────────────────────────────────────────────
    permissions = [
        # system
        ("users:manage",        "Create, list, delete users"),
        ("quota:manage",        "View and change global storage quota"),
        ("registration:manage", "Generate / rotate / disable registration key"),
        ("audit:read",          "Read audit log"),
        ("audit:export",        "Export audit log to CSV/JSON"),
        # file/space actions
        ("files:read",          "List, view, download files"),
        ("files:write",         "Upload, mkdir, rename, move"),
        ("files:delete",        "Move to trash, restore, purge"),
        ("files:share",         "Create public links, manage share members"),
    ]
    for code, desc in permissions:
        op.execute(
            f"INSERT OR IGNORE INTO permissions(code, description) VALUES ('{code}', '{desc}')"
        )

    # ── seed roles ────────────────────────────────────────────────────────
    roles = [
        ("admin",         "system", "Full system administration"),
        ("user",          "system", "Default role for regular users"),
        ("share:owner",   "share",  "Full control of a shared space"),
        ("share:editor",  "share",  "Read/write/delete files in a shared space"),
        ("share:viewer",  "share",  "Read-only access to a shared space"),
    ]
    for name, scope, desc in roles:
        op.execute(
            f"INSERT OR IGNORE INTO roles(name, scope, description) "
            f"VALUES ('{name}', '{scope}', '{desc}')"
        )

    # ── role → permissions mapping ────────────────────────────────────────
    role_perms = {
        "admin": [
            "users:manage", "quota:manage", "registration:manage",
            "audit:read", "audit:export",
        ],
        "user": [],
        "share:owner":  ["files:read", "files:write", "files:delete", "files:share"],
        "share:editor": ["files:read", "files:write", "files:delete"],
        "share:viewer": ["files:read"],
    }
    for role_name, perms in role_perms.items():
        for perm_code in perms:
            op.execute(f"""
                INSERT OR IGNORE INTO role_permissions(role_id, permission_id)
                SELECT r.id, p.id FROM roles r, permissions p
                WHERE r.name = '{role_name}' AND p.code = '{perm_code}'
            """)


def downgrade() -> None:
    # SQLite — drop and recreate share_members without `role` column via batch mode
    with op.batch_alter_table("share_members") as batch:
        batch.drop_column("role")
    op.execute("DROP TABLE IF EXISTS user_roles")
    op.execute("DROP TABLE IF EXISTS role_permissions")
    op.execute("DROP TABLE IF EXISTS permissions")
    op.execute("DROP TABLE IF EXISTS roles")

"""settings.rules for the Bishop (R-39)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-09 10:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# sync-permissions creates permission rows but never edits an existing role, so an existing
# Bishop role gains the key here. A fresh database gets both from the catalogue.
UP = """
INSERT INTO permissions (key, description, "group", is_sensitive)
VALUES ('settings.rules', 'Change automatic rules and who gets alerts', 'Administration', false)
ON CONFLICT DO NOTHING;
INSERT INTO role_permissions (role_id, permission_key)
SELECT r.id, 'settings.rules' FROM roles r WHERE r.system_key = 'bishop'
ON CONFLICT DO NOTHING;
"""
DOWN = "DELETE FROM permissions WHERE key = 'settings.rules';"  # cascades to role_permissions


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)

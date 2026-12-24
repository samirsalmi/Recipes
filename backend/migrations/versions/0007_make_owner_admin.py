"""make the app owner's account (samir.salmi) an admin

The owner has no shell on the host, so this runs with `alembic upgrade head` on deploy. It only
sets is_admin for that username and does nothing if the account doesn't exist yet (then
register it first and deploy again, or set the flag another way).

Revision ID: 0007_make_owner_admin
Revises: 0006_app_settings
Create Date: 2026-12-24
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_make_owner_admin"
down_revision: Union[str, Sequence[str], None] = "0006_app_settings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNER_USERNAME = "samir.salmi"
MAKE_ADMIN = sa.text("UPDATE users SET is_admin = true WHERE lower(username) = :username")


def upgrade() -> None:
    op.get_bind().execute(MAKE_ADMIN, {"username": OWNER_USERNAME})


def downgrade() -> None:
    # Leaves the flag alone: an admin may have been made on purpose since.
    pass

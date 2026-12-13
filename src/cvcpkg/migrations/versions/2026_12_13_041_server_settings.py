# SPDX-License-Identifier: MIT
# Copyright (c) 2026 CyberPC Angel, LLC

"""server_settings: server-wide settings an admin stores in the database

Revision ID: 041
Revises: 040
Create Date: 2026-12-13

Each organization's storage cap has always lived on its row
(``organizations.storage_limit_bytes``).  The server-wide caps did not: the
global cache cap and the cap a new org starts with came from
``CVCPKG_GLOBAL_CACHE_STORAGE_LIMIT_BYTES`` / ``CVCPKG_ORG_STORAGE_LIMIT_BYTES``,
and ``PATCH /v1/admin/settings`` changed them only in memory, so the next
restart or deploy dropped the change.

One row per setting an admin has stored.  A row wins over the env var, which
wins over the built-in default.  Nothing is seeded: a server keeps reading its
env var until an admin stores a value.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "041"
down_revision: str | None = "040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "server_settings" in insp.get_table_names():
        return
    op.create_table(
        "server_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.BigInteger, nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("updated_by", sa.String(255), nullable=False, server_default=""),
    )


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "server_settings" in insp.get_table_names():
        op.drop_table("server_settings")

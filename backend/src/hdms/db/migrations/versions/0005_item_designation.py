"""0005: «Обозначение ЕСКД» изделия (item_master.designation) — альтернативный ключ для импорта.

Источники — сборки КОМПАС, схемы QET, платы Altium — ссылаются на собственные изделия
по обозначению ЕСКД (3111.10010.000); импорт разрешает его в артикул реестра (REQ-IMP-08, п. 1а).
Уникально, необязательно.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE item_master ADD COLUMN designation VARCHAR(32)")
    op.execute(
        "CREATE UNIQUE INDEX uq_item_master_designation ON item_master (designation) WHERE designation IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_item_master_designation")
    op.execute("ALTER TABLE item_master DROP COLUMN IF EXISTS designation")

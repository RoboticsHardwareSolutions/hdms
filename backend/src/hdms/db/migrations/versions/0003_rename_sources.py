"""0003: коды источников состава — ECAD (схема QET) и PCB (плата Altium) вместо ECAD_QET / ECAD_ALTIUM.

Решение пользователя (2026-12-18): обозначения в UI и в базе должны совпадать. Коды MCAD, GENERIC,
MANUAL не меняются. Существующие строки переименовываются; CHECK-ограничение пересоздаётся.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE structure_line SET source_system = 'ECAD' WHERE source_system = 'ECAD_QET'")
    op.execute(
        "UPDATE structure_line SET source_system = 'PCB' WHERE source_system = 'ECAD_ALTIUM'"
    )
    op.execute(
        "ALTER TABLE structure_line DROP CONSTRAINT IF EXISTS structure_line_source_system_check"
    )
    op.execute(
        "ALTER TABLE structure_line ADD CONSTRAINT structure_line_source_system_check "
        "CHECK (source_system IN ('MCAD','ECAD','PCB','GENERIC','MANUAL'))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE structure_line DROP CONSTRAINT IF EXISTS structure_line_source_system_check"
    )
    op.execute(
        "ALTER TABLE structure_line ADD CONSTRAINT structure_line_source_system_check "
        "CHECK (source_system IN ('MCAD','ECAD_QET','ECAD_ALTIUM','GENERIC','MANUAL'))"
    )
    op.execute("UPDATE structure_line SET source_system = 'ECAD_QET' WHERE source_system = 'ECAD'")
    op.execute(
        "UPDATE structure_line SET source_system = 'ECAD_ALTIUM' WHERE source_system = 'PCB'"
    )

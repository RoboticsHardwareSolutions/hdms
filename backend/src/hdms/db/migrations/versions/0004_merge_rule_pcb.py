"""0004: правило склейки принимает значение PCB (ТЗ §8.6 — источники MCAD, ECAD, PCB).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-18
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE product_merge_rule DROP CONSTRAINT IF EXISTS product_merge_rule_rule_check"
    )
    op.execute(
        "ALTER TABLE product_merge_rule ADD CONSTRAINT product_merge_rule_rule_check "
        "CHECK (rule IN ('MAX','MCAD','ECAD','PCB','SUM'))"
    )


def downgrade() -> None:
    op.execute("UPDATE product_merge_rule SET rule = 'ECAD' WHERE rule = 'PCB'")
    op.execute(
        "ALTER TABLE product_merge_rule DROP CONSTRAINT IF EXISTS product_merge_rule_rule_check"
    )
    op.execute(
        "ALTER TABLE product_merge_rule ADD CONSTRAINT product_merge_rule_rule_check "
        "CHECK (rule IN ('MAX','MCAD','ECAD','SUM'))"
    )

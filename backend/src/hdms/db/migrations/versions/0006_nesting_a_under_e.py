"""0006: сборка A допустима в составе электрики E (REQ-ART-06; решение Q18 от 2026-12-19).

Схема ссылается на сборочные узлы со своим обозначением ЕСКД — привод движения, модуль
энергетический. До правки такие позиции блокировали импорт: потомок типа A не допускался под
родителем типа E. Циклы A → E → A по-прежнему ловит проверка REQ-DM-05.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-19
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# текст функции — как в миграции 0002; __E__ — допустимые типы потомков под электрикой E
NESTING_GUARD = """
CREATE OR REPLACE FUNCTION hdms_nesting_guard() RETURNS trigger AS $$
DECLARE v_parent_type char(1); v_child_type char(1); v_allowed text;
BEGIN
    SELECT m.item_type INTO v_parent_type
      FROM item_revision r JOIN item_master m ON m.item_id = r.item_id
     WHERE r.revision_id = NEW.parent_rev_id;
    IF v_parent_type IS NULL OR v_parent_type NOT IN ('A','E','B','C') THEN
        RAISE EXCEPTION 'NESTING: у изделия типа % не может быть состава', COALESCE(v_parent_type, '?')
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    v_allowed := CASE v_parent_type WHEN 'A' THEN 'ADEBCG' WHEN 'E' THEN '__E__' WHEN 'B' THEN 'BE' WHEN 'C' THEN 'ED' END;
    IF NEW.child_id IS NOT NULL THEN
        SELECT item_type INTO v_child_type FROM item_master WHERE item_id = NEW.child_id;
        IF v_child_type IS NULL OR position(v_child_type IN v_allowed) = 0 THEN
            RAISE EXCEPTION 'NESTING: потомок типа % не допускается под родителем типа %', COALESCE(v_child_type, '?'), v_parent_type
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql
"""


def upgrade() -> None:
    op.execute(NESTING_GUARD.replace("__E__", "AEBCD"))


def downgrade() -> None:
    op.execute(NESTING_GUARD.replace("__E__", "EBCD"))

"""0002: инварианты на уровне СУБД (REQ-DM-02: «обеспечивает триггер СУБД, а не только backend»).

- неизменность состава и файлов ревизии вне In_Development (REQ-DM-02), допустимые переходы статуса
  (REQ-LC-04) и запрет удалять утверждённые ревизии (REQ-DM-07);
- неизменность составляющих артикула (REQ-ART-05) и запрет физического удаления мастер-записи;
- правила вложенности (REQ-ART-06);
- product_line / product_merge_rule / option_* / configuration — только для продукта P (§7);
- pg_trgm-индекс для поиска по реестру (REQ-NF-06).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UP = """
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- REQ-DM-02 / REQ-LC-04 / REQ-DM-07: ревизии ----------------------------------------------
CREATE OR REPLACE FUNCTION hdms_revision_status_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'In_Development' THEN
            RAISE EXCEPTION 'IMMUTABLE: ревизию % нельзя удалить — статус %', OLD.revision_id, OLD.status
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN OLD;
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        IF NOT (OLD.status = 'In_Development' AND NEW.status = 'Approved')
           AND NOT (OLD.status = 'Approved' AND NEW.status = 'Obsolete') THEN
            RAISE EXCEPTION 'IMMUTABLE: переход статуса % -> % недопустим', OLD.status, NEW.status
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END IF;
    IF OLD.status <> 'In_Development' AND
       (NEW.change_note, NEW.source_repo, NEW.source_tag, NEW.source_commit, NEW.params)
       IS DISTINCT FROM
       (OLD.change_note, OLD.source_repo, OLD.source_tag, OLD.source_commit, OLD.params) THEN
        RAISE EXCEPTION 'IMMUTABLE: данные утверждённой ревизии % не изменяются', OLD.revision_id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_revision_status_guard BEFORE UPDATE OR DELETE ON item_revision
    FOR EACH ROW EXECUTE FUNCTION hdms_revision_status_guard();

CREATE OR REPLACE FUNCTION hdms_revision_children_guard() RETURNS trigger AS $$
DECLARE v_rev_id bigint; v_status text; v_col text;
BEGIN
    -- общая для structure_line (parent_rev_id) и revision_file (revision_id)
    v_col := CASE TG_TABLE_NAME WHEN 'revision_file' THEN 'revision_id' ELSE 'parent_rev_id' END;
    IF TG_OP = 'DELETE' THEN
        v_rev_id := (to_jsonb(OLD) ->> v_col)::bigint;
    ELSE
        v_rev_id := (to_jsonb(NEW) ->> v_col)::bigint;
    END IF;
    SELECT status INTO v_status FROM item_revision WHERE revision_id = v_rev_id;
    IF v_status IS DISTINCT FROM 'In_Development' THEN
        RAISE EXCEPTION 'IMMUTABLE: ревизия % в статусе % — состав и файлы не изменяются', v_rev_id, v_status
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_structure_line_guard BEFORE INSERT OR UPDATE OR DELETE ON structure_line
    FOR EACH ROW EXECUTE FUNCTION hdms_revision_children_guard();
CREATE TRIGGER trg_revision_file_guard BEFORE INSERT OR UPDATE OR DELETE ON revision_file
    FOR EACH ROW EXECUTE FUNCTION hdms_revision_children_guard();

-- REQ-ART-06: правила вложенности ------------------------------------------------------------------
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
    v_allowed := CASE v_parent_type WHEN 'A' THEN 'ADEBCG' WHEN 'E' THEN 'EBCD' WHEN 'B' THEN 'BE' WHEN 'C' THEN 'ED' END;
    IF NEW.child_id IS NOT NULL THEN
        SELECT item_type INTO v_child_type FROM item_master WHERE item_id = NEW.child_id;
        IF v_child_type IS NULL OR position(v_child_type IN v_allowed) = 0 THEN
            RAISE EXCEPTION 'NESTING: потомок типа % не допускается под родителем типа %', COALESCE(v_child_type, '?'), v_parent_type
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_structure_line_nesting BEFORE INSERT OR UPDATE OF parent_rev_id, child_id, component_id
    ON structure_line FOR EACH ROW EXECUTE FUNCTION hdms_nesting_guard();

-- REQ-ART-05: артикул не меняется, мастер-запись физически не удаляется ------------------------------
CREATE OR REPLACE FUNCTION hdms_item_master_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'IMMUTABLE: мастер-запись % не удаляется физически — только deleted_at', OLD.display_sku
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF (NEW.project_code, NEW.item_type, NEW.group_code, NEW.sequence_number)
       IS DISTINCT FROM (OLD.project_code, OLD.item_type, OLD.group_code, OLD.sequence_number) THEN
        RAISE EXCEPTION 'IMMUTABLE: составляющие артикула не изменяются'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_item_master_guard BEFORE UPDATE OR DELETE ON item_master
    FOR EACH ROW EXECUTE FUNCTION hdms_item_master_guard();

-- §7: таблицы продукта ссылаются только на изделия типа P -----------------------------------------
CREATE OR REPLACE FUNCTION hdms_product_guard() RETURNS trigger AS $$
DECLARE v_type char(1);
BEGIN
    SELECT item_type INTO v_type FROM item_master WHERE item_id = NEW.product_id;
    IF v_type IS DISTINCT FROM 'P' THEN
        RAISE EXCEPTION 'PRODUCT: изделие % не является продуктом P', NEW.product_id
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_product_line_guard  BEFORE INSERT OR UPDATE OF product_id ON product_line       FOR EACH ROW EXECUTE FUNCTION hdms_product_guard();
CREATE TRIGGER trg_merge_rule_guard   BEFORE INSERT OR UPDATE OF product_id ON product_merge_rule  FOR EACH ROW EXECUTE FUNCTION hdms_product_guard();
CREATE TRIGGER trg_option_group_guard BEFORE INSERT OR UPDATE OF product_id ON option_group        FOR EACH ROW EXECUTE FUNCTION hdms_product_guard();
CREATE TRIGGER trg_product_opt_guard  BEFORE INSERT OR UPDATE OF product_id ON product_option      FOR EACH ROW EXECUTE FUNCTION hdms_product_guard();
CREATE TRIGGER trg_configuration_guard BEFORE INSERT OR UPDATE OF product_id ON configuration      FOR EACH ROW EXECUTE FUNCTION hdms_product_guard();

-- Имена уникальных约束 — по конвенции проекта (ORM-модели ссылаются на эти имена; alembic check).
-- PostgreSQL обрезал автоимя item_master до 63 символов: ..._sequence_numb_key
ALTER TABLE item_master    RENAME CONSTRAINT item_master_project_code_item_type_group_code_sequence_numb_key TO uq_item_master_number;
ALTER TABLE item_revision  RENAME CONSTRAINT item_revision_item_id_revision_code_key TO uq_item_revision_code;
ALTER TABLE revision_file  RENAME CONSTRAINT revision_file_revision_id_file_name_key TO uq_revision_file_name;
ALTER TABLE option_group   RENAME CONSTRAINT option_group_product_id_code_key TO uq_option_group_code;
ALTER TABLE product_option RENAME CONSTRAINT product_option_product_id_code_key TO uq_product_option_code;
ALTER TABLE configuration  RENAME CONSTRAINT configuration_product_id_name_key TO uq_configuration_name;

-- REQ-NF-06: поиск по реестру ≤ 300 мс ---------------------------------------------------------------
CREATE INDEX IF NOT EXISTS ix_item_master_trgm ON item_master
    USING gin ((display_sku || ' ' || name) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_component_trgm ON component
    USING gin ((mpn || ' ' || description) gin_trgm_ops);
"""

DOWN = """
ALTER TABLE configuration  RENAME CONSTRAINT uq_configuration_name TO configuration_product_id_name_key;
ALTER TABLE product_option RENAME CONSTRAINT uq_product_option_code TO product_option_product_id_code_key;
ALTER TABLE option_group   RENAME CONSTRAINT uq_option_group_code TO option_group_product_id_code_key;
ALTER TABLE revision_file  RENAME CONSTRAINT uq_revision_file_name TO revision_file_revision_id_file_name_key;
ALTER TABLE item_revision  RENAME CONSTRAINT uq_item_revision_code TO item_revision_item_id_revision_code_key;
ALTER TABLE item_master    RENAME CONSTRAINT uq_item_master_number TO item_master_project_code_item_type_group_code_sequence_numb_key;
DROP INDEX IF EXISTS ix_component_trgm;
DROP INDEX IF EXISTS ix_item_master_trgm;
DROP TRIGGER IF EXISTS trg_configuration_guard ON configuration;
DROP TRIGGER IF EXISTS trg_product_opt_guard ON product_option;
DROP TRIGGER IF EXISTS trg_option_group_guard ON option_group;
DROP TRIGGER IF EXISTS trg_merge_rule_guard ON product_merge_rule;
DROP TRIGGER IF EXISTS trg_product_line_guard ON product_line;
DROP FUNCTION IF EXISTS hdms_product_guard();
DROP TRIGGER IF EXISTS trg_item_master_guard ON item_master;
DROP FUNCTION IF EXISTS hdms_item_master_guard();
DROP TRIGGER IF EXISTS trg_structure_line_nesting ON structure_line;
DROP FUNCTION IF EXISTS hdms_nesting_guard();
DROP TRIGGER IF EXISTS trg_revision_file_guard ON revision_file;
DROP TRIGGER IF EXISTS trg_structure_line_guard ON structure_line;
DROP FUNCTION IF EXISTS hdms_revision_children_guard();
DROP TRIGGER IF EXISTS trg_revision_status_guard ON item_revision;
DROP FUNCTION IF EXISTS hdms_revision_status_guard();
DROP EXTENSION IF EXISTS pg_trgm;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)

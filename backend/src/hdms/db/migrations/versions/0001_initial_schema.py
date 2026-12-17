"""0001: начальная схема = Приложение A ТЗ (ред. 0.4 с правками Q10–Q14).

Таблицы перечислены в порядке зависимостей, индексы — вслед за таблицами.
Не входит (MVP-1): триггеры неизменности Approved/Obsolete (REQ-DM-02) и правил
вложенности (REQ-ART-06), триггеры item_type = 'P' для product_* (MVP-2),
pg_trgm-индексы для поиска (REQ-NF-06).

Ручная миграция: пока нет ORM-моделей, ``alembic revision --autogenerate`` запрещён.

Revision ID: 0001
Revises:
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

DDL = """
-- Справочники и пользователи ---------------------------------------------
CREATE TABLE app_user (
    user_id         BIGSERIAL PRIMARY KEY,
    login           VARCHAR(64)  NOT NULL UNIQUE,
    full_name       VARCHAR(255) NOT NULL,
    roles           TEXT[]       NOT NULL DEFAULT '{}',   -- кэш ролей из групп LDAP (REQ-ROLE-03)
    auth_source     VARCHAR(8)   NOT NULL DEFAULT 'ldap' CHECK (auth_source IN ('ldap','local')),
    password_hash   TEXT,                               -- только аварийный администратор (auth_source = local)
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE
);

-- Токены доступа: api — персональные токены скриптов без срока (REQ-ROLE-02),
-- session — сеанс UI с ограниченным сроком (REQ-ROLE-03); хранится только хеш
CREATE TABLE auth_token (
    token_hash   CHAR(64)     PRIMARY KEY,               -- sha256(pepper || token)
    user_id      BIGINT       NOT NULL REFERENCES app_user,
    kind         VARCHAR(8)   NOT NULL CHECK (kind IN ('api','session')),
    label        TEXT,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    expires_at   TIMESTAMPTZ,                            -- NULL = без срока
    last_used_at TIMESTAMPTZ,
    revoked_at   TIMESTAMPTZ
);
CREATE INDEX ix_auth_token_user ON auth_token (user_id);

-- Соответствие «группа LDAP → роль» (REQ-ROLE-03); ведёт Администратор
CREATE TABLE ldap_group_role (
    group_dn    TEXT         PRIMARY KEY,
    role        VARCHAR(16)  NOT NULL CHECK (role IN ('reader','engineer','approver','admin')),
    updated_by  BIGINT       NOT NULL REFERENCES app_user,
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE project (
    project_code CHAR(2) PRIMARY KEY CHECK (project_code ~ '^[A-Z]{2}$'),
    title        VARCHAR(255) NOT NULL
);

CREATE TABLE item_group (
    project_code CHAR(2) NOT NULL REFERENCES project,
    item_type    CHAR(1) NOT NULL CHECK (item_type IN ('P','A','D','E','B','C','G')),
    group_code   CHAR(2) NOT NULL CHECK (group_code ~ '^[A-Z0-9]{2}$'),
    title        VARCHAR(255) NOT NULL,
    PRIMARY KEY (project_code, item_type, group_code)
);

-- Счётчик номеров: нижняя граница поиска свободного номера (REQ-ART-03); строка блокируется FOR UPDATE
CREATE TABLE item_counter (
    project_code CHAR(2) NOT NULL,
    item_type    CHAR(1) NOT NULL CHECK (item_type IN ('P','A','D','E','B','C','G')),
    group_code   CHAR(2) NOT NULL,
    next_number  INT     NOT NULL DEFAULT 0 CHECK (next_number BETWEEN 0 AND 100000),
    PRIMARY KEY (project_code, item_type, group_code),
    FOREIGN KEY (project_code, item_type, group_code) REFERENCES item_group
);

-- Составные части -----------------------------------------------------------
-- Каталог покупных изделий без собственного артикула (REQ-ART-07, 08)
CREATE TABLE component (
    component_id    BIGSERIAL PRIMARY KEY,
    mpn             VARCHAR(100) NOT NULL UNIQUE,          -- нормализованный MPN (strip, upper) или обозначение по стандарту — REQ-ART-09
    manufacturer    VARCHAR(255),
    description     VARCHAR(255) NOT NULL,
    uom             VARCHAR(4)   NOT NULL DEFAULT 'шт' CHECK (uom IN ('шт','м','кг','м2','л')),
    analogs         TEXT[]       NOT NULL DEFAULT '{}',
    is_mechatronic  BOOLEAN      NOT NULL DEFAULT FALSE,  -- ставится при первом импорте MCAD
    attrs           JSONB        NOT NULL DEFAULT '{}',   -- Footprint, Comment, JLCPCB Part …
    created_by      BIGINT REFERENCES app_user,           -- кто создал; заполняется и при автоматическом создании при импорте (REQ-IMP-08)
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE item_master (
    item_id         BIGSERIAL PRIMARY KEY,
    project_code    CHAR(2) NOT NULL,
    item_type       CHAR(1) NOT NULL CHECK (item_type IN ('P','A','D','E','B','C','G')),
    group_code      CHAR(2) NOT NULL,
    sequence_number INT     NOT NULL CHECK (sequence_number BETWEEN 0 AND 99999),
    display_sku     VARCHAR(12) GENERATED ALWAYS AS (
        project_code || item_type || '.' || group_code || '.' || LPAD(sequence_number::text, 5, '0')
    ) STORED UNIQUE,
    name            VARCHAR(255) NOT NULL,
    uom             VARCHAR(4)   NOT NULL DEFAULT 'шт' CHECK (uom IN ('шт','м','кг','м2','л')),
    base_component  BIGINT       REFERENCES component,  -- доработанное покупное изделие (REQ-ART-07)
    repo_url        TEXT,                       -- для E/B: репозиторий схемы / платы (REQ-IMP-09)
    created_by      BIGINT       NOT NULL REFERENCES app_user,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,                -- логическое удаление; номер остаётся занят (REQ-ART-05)
    UNIQUE (project_code, item_type, group_code, sequence_number),
    FOREIGN KEY (project_code, item_type, group_code) REFERENCES item_group
);


CREATE TABLE item_revision (
    revision_id    BIGSERIAL PRIMARY KEY,
    item_id        BIGINT  NOT NULL REFERENCES item_master,
    revision_code  CHAR(2) NOT NULL CHECK (revision_code ~ '^[0-9]{2}$'),
    status         VARCHAR(16) NOT NULL DEFAULT 'In_Development'
                   CHECK (status IN ('In_Development','Approved','Obsolete')),
    change_note    TEXT,
    notice_number  VARCHAR(20),                -- этап 3: заменяется ссылкой на ECO
    created_by     BIGINT NOT NULL REFERENCES app_user,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    approved_by    BIGINT REFERENCES app_user,
    approved_at    TIMESTAMPTZ,
    source_repo    TEXT,                       -- E/B: релиз, из которого создана ревизия
    source_tag     VARCHAR(64),
    source_commit  VARCHAR(64) CHECK (source_commit IS NULL OR source_commit ~ '^[0-9a-f]{40}([0-9a-f]{24})?$'),  -- SHA-1 или SHA-256
    params         JSONB NOT NULL DEFAULT '{}', -- B: board_options.txt
    UNIQUE (item_id, revision_code),
    CONSTRAINT chk_approval CHECK ((status = 'In_Development') = (approved_at IS NULL))
);
CREATE UNIQUE INDEX uq_one_draft ON item_revision (item_id) WHERE status = 'In_Development';
CREATE UNIQUE INDEX uq_rev_tag   ON item_revision (item_id, source_tag) WHERE source_tag IS NOT NULL;
CREATE INDEX ix_rev_resolve ON item_revision (item_id, approved_at DESC);

CREATE TABLE revision_file (
    file_id      BIGSERIAL PRIMARY KEY,
    revision_id  BIGINT NOT NULL REFERENCES item_revision ON DELETE CASCADE,
    file_name    TEXT   NOT NULL,
    file_role    VARCHAR(16) NOT NULL
                 CHECK (file_role IN ('model','drawing','schematic','pcb','manual','other')),
    storage_key  TEXT     NOT NULL,
    sha256       CHAR(64) NOT NULL,
    size_bytes   BIGINT   NOT NULL,
    uploaded_by  BIGINT   NOT NULL REFERENCES app_user,
    uploaded_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (revision_id, file_name)
);

-- Состав ревизии A/B/C/E (заморожен после утверждения) ---------------------
CREATE TABLE structure_line (
    line_id        BIGSERIAL PRIMARY KEY,
    parent_rev_id  BIGINT NOT NULL REFERENCES item_revision ON DELETE CASCADE,
    child_id       BIGINT REFERENCES item_master,
    component_id   BIGINT REFERENCES component,
    quantity       NUMERIC(12,3) NOT NULL CHECK (quantity > 0),
    source_system  VARCHAR(12) NOT NULL
                   CHECK (source_system IN ('MCAD','ECAD_QET','ECAD_ALTIUM','GENERIC','MANUAL')),
    ref_des        TEXT[] NOT NULL DEFAULT '{}',
    note           TEXT,
    CONSTRAINT chk_one_child CHECK (num_nonnulls(child_id, component_id) = 1)
);
CREATE UNIQUE INDEX uq_sl_item ON structure_line (parent_rev_id, child_id, source_system)
    WHERE child_id IS NOT NULL;
CREATE UNIQUE INDEX uq_sl_comp ON structure_line (parent_rev_id, component_id, source_system)
    WHERE component_id IS NOT NULL;
-- Триггеры: запрет INSERT/UPDATE/DELETE в structure_line и revision_file,
-- если item_revision.status <> 'In_Development'; проверка правил вложенности (REQ-ART-06).

-- 150% состав продукта P (применимость по дате и опциям) -------------------
CREATE TABLE product_line (
    line_id         BIGSERIAL PRIMARY KEY,
    product_id      BIGINT NOT NULL REFERENCES item_master,   -- триггер: item_type = 'P'
    child_id        BIGINT NOT NULL REFERENCES item_master,
    quantity        NUMERIC(12,3) NOT NULL CHECK (quantity > 0),
    selection_rule  TEXT,                                      -- NULL = всегда
    valid_from      TIMESTAMPTZ NOT NULL,
    valid_to        TIMESTAMPTZ,                               -- NULL = действует
    notice_number   VARCHAR(20),
    eco_id          BIGINT,                                    -- этап 3
    created_by      BIGINT NOT NULL REFERENCES app_user,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_interval CHECK (valid_to IS NULL OR valid_to > valid_from)
);
CREATE INDEX ix_pl_effective ON product_line (product_id, valid_from, valid_to);

-- Правило склейки MCAD/ECAD для компонента продукта (REQ-REC-05); версионируется датами, как product_line
CREATE TABLE product_merge_rule (
    rule_id       BIGSERIAL PRIMARY KEY,
    product_id    BIGINT NOT NULL REFERENCES item_master,   -- триггер: item_type = 'P'
    component_id  BIGINT NOT NULL REFERENCES component,
    rule          VARCHAR(4) NOT NULL CHECK (rule IN ('MAX','MCAD','ECAD','SUM')),
    note          TEXT NOT NULL,
    valid_from    TIMESTAMPTZ NOT NULL,
    valid_to      TIMESTAMPTZ,                               -- NULL = действует
    created_by    BIGINT NOT NULL REFERENCES app_user,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_merge_interval CHECK (valid_to IS NULL OR valid_to > valid_from)
);
CREATE INDEX ix_pmr_effective ON product_merge_rule (product_id, component_id, valid_from, valid_to);

CREATE TABLE option_group (
    group_id    BIGSERIAL PRIMARY KEY,
    product_id  BIGINT NOT NULL REFERENCES item_master,
    code        VARCHAR(40) NOT NULL,
    mode        VARCHAR(12) NOT NULL CHECK (mode IN ('ANY','AT_MOST_ONE','EXACTLY_ONE')),
    UNIQUE (product_id, code)
);

CREATE TABLE product_option (
    option_id   BIGSERIAL PRIMARY KEY,
    product_id  BIGINT NOT NULL REFERENCES item_master,
    code        VARCHAR(40) NOT NULL
                CHECK (code ~ '^[A-Z][A-Z0-9_]*$' AND code NOT IN ('AND','OR','NOT')),
    title       VARCHAR(255) NOT NULL,
    group_id    BIGINT REFERENCES option_group,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (product_id, code)
);

CREATE TABLE configuration (
    config_id   BIGSERIAL PRIMARY KEY,
    product_id  BIGINT NOT NULL REFERENCES item_master,
    name        VARCHAR(100) NOT NULL,
    options     TEXT[] NOT NULL DEFAULT '{}',
    order_ref   VARCHAR(50),
    created_by  BIGINT NOT NULL REFERENCES app_user,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (product_id, name)
);

-- Журнал ---------------------------------------------------------------------
CREATE TABLE audit_log (
    event_id   BIGSERIAL PRIMARY KEY,
    at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id    BIGINT REFERENCES app_user,
    entity     VARCHAR(30) NOT NULL,
    entity_id  BIGINT,                                   -- численный ключ сущности (item_master, item_revision …)
    entity_key TEXT,                                     -- текстовый ключ (артикул, код проекта, составной ключ группы)
    action     VARCHAR(30) NOT NULL,
    payload    JSONB,
    CONSTRAINT chk_audit_target CHECK (num_nonnulls(entity_id, entity_key) = 1)
);
CREATE INDEX ix_audit_entity     ON audit_log (entity, entity_id);
CREATE INDEX ix_audit_entity_key ON audit_log (entity, entity_key);
"""


def upgrade() -> None:
    op.execute(DDL)


def downgrade() -> None:
    op.execute("""
    op.execute('DROP TABLE IF EXISTS audit_log CASCADE')
    op.execute('DROP TABLE IF EXISTS configuration CASCADE')
    op.execute('DROP TABLE IF EXISTS product_option CASCADE')
    op.execute('DROP TABLE IF EXISTS option_group CASCADE')
    op.execute('DROP TABLE IF EXISTS product_merge_rule CASCADE')
    op.execute('DROP TABLE IF EXISTS product_line CASCADE')
    op.execute('DROP TABLE IF EXISTS structure_line CASCADE')
    op.execute('DROP TABLE IF EXISTS revision_file CASCADE')
    op.execute('DROP TABLE IF EXISTS item_revision CASCADE')
    op.execute('DROP TABLE IF EXISTS item_master CASCADE')
    op.execute('DROP TABLE IF EXISTS component CASCADE')
    op.execute('DROP TABLE IF EXISTS item_counter CASCADE')
    op.execute('DROP TABLE IF EXISTS item_group CASCADE')
    op.execute('DROP TABLE IF EXISTS project CASCADE')
    op.execute('DROP TABLE IF EXISTS ldap_group_role CASCADE')
    op.execute('DROP TABLE IF EXISTS auth_token CASCADE')
    op.execute('DROP TABLE IF EXISTS app_user CASCADE')
""")

-- ============================================================
-- liturgio-api row access: user groups + who may read which
-- chant source (chants.origin_source) and book (p_sources code
-- used as books.book / lit_part_sources.book / ...).
--
-- Enforced by liturgio-api/access.py on every statement the API
-- runs; edited on the admin page /admin. Rules:
--   * admins see everything
--   * no row here = administrators only (new books start hidden)
--   * LOCAL chants and the GNM* books are administrators only by
--     rule in access.py, whatever these tables say
--
-- resource_code has no FK: chant sources have no parameter table,
-- and on DO these tables outlive every refresh of p_sources.
-- Like app_user, all five tables live separately on DO:
-- scripts/sync_to_do.py never copies them (KEEP_ON_DO). There the
-- admin page writes as its own DB user, which can touch nothing else:
--   CREATE USER 'liturgio_acl'@'%' IDENTIFIED BY '<generated>';
--   GRANT SELECT, INSERT, UPDATE, DELETE ON liturgio.app_group         TO 'liturgio_acl'@'%';
--   GRANT SELECT, INSERT, UPDATE, DELETE ON liturgio.app_group_member  TO 'liturgio_acl'@'%';
--   GRANT SELECT, INSERT, UPDATE, DELETE ON liturgio.access_policy     TO 'liturgio_acl'@'%';
--   GRANT SELECT, INSERT, UPDATE, DELETE ON liturgio.access_user_grant  TO 'liturgio_acl'@'%';
--   GRANT SELECT, INSERT, UPDATE, DELETE ON liturgio.access_group_grant TO 'liturgio_acl'@'%';
-- ============================================================

CREATE TABLE IF NOT EXISTS app_group (
    group_id    INT UNSIGNED  NOT NULL AUTO_INCREMENT PRIMARY KEY,
    group_name  VARCHAR(80)   NOT NULL,
    notes       VARCHAR(500)  NULL,
    created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_app_group_name (group_name)
);

CREATE TABLE IF NOT EXISTS app_group_member (
    group_id  INT UNSIGNED  NOT NULL,
    user_id   INT UNSIGNED  NOT NULL,
    PRIMARY KEY (group_id, user_id),
    KEY ix_group_member_user (user_id),
    CONSTRAINT fk_group_member_group FOREIGN KEY (group_id) REFERENCES app_group (group_id) ON DELETE CASCADE,
    CONSTRAINT fk_group_member_user  FOREIGN KEY (user_id)  REFERENCES app_user (user_id)   ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS access_policy (
    resource_kind  ENUM('CHANT_SOURCE','BOOK') NOT NULL,
    resource_code  VARCHAR(40)   NOT NULL,      -- chants.origin_source | p_sources.source_code
    is_public      TINYINT       NOT NULL DEFAULT 0,   -- 1 = anyone, signed in or not
    updated_by     INT UNSIGNED  NULL,
    updated_at     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (resource_kind, resource_code),
    CONSTRAINT fk_access_policy_user FOREIGN KEY (updated_by) REFERENCES app_user (user_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS access_user_grant (
    resource_kind  ENUM('CHANT_SOURCE','BOOK') NOT NULL,
    resource_code  VARCHAR(40)   NOT NULL,
    user_id        INT UNSIGNED  NOT NULL,
    PRIMARY KEY (resource_kind, resource_code, user_id),
    CONSTRAINT fk_access_user_grant FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS access_group_grant (
    resource_kind  ENUM('CHANT_SOURCE','BOOK') NOT NULL,
    resource_code  VARCHAR(40)   NOT NULL,
    group_id       INT UNSIGNED  NOT NULL,
    PRIMARY KEY (resource_kind, resource_code, group_id),
    CONSTRAINT fk_access_group_grant FOREIGN KEY (group_id) REFERENCES app_group (group_id) ON DELETE CASCADE
);

-- The chant browser is public, so GregoBase's own (already public) chants are.
-- Books are assigned one by one on /admin.
INSERT IGNORE INTO access_policy (resource_kind, resource_code, is_public)
VALUES ('CHANT_SOURCE', 'GREGOBASE', 1);

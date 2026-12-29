-- 2026-12-29: the list of chant sources moves out of CHECK chk_chants_origin into p_chant_source.
--
--   mysql -u <user> -p liturgio < sql/migrate-chant-source-2026-12-29.sql
--
-- Safe to re-run. A chant that breaks the new rule, or has a source not seeded below, makes its
-- ALTER fail and leaves the old constraint in place.

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS p_chant_source (
  source_code varchar(20) NOT NULL,
  display_name varchar(100) NOT NULL,
  sort_order int NOT NULL,
  notes text,
  PRIMARY KEY (source_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The no-op update leaves existing rows as they are.
INSERT INTO p_chant_source (source_code, display_name, sort_order, notes) VALUES
  ('GREGOBASE', 'GregoBase', 10, 'Imported from the gregobase_chants staging table by liturgio_tools.chants_import'),
  ('LOCAL', 'Liturgio’s own chants', 20, 'Made here: chant_uuid local:<uuid>, no origin_id'),
  ('AUTH_TEST', 'Access test', 99, 'Throwaway copies, liturgio-tools/scripts/auth_test_rows.py')
ON DUPLICATE KEY UPDATE source_code = source_code;

-- A LOCAL row is 'local:<uuid>' with no origin_id; any other is '<lower(origin_source)>:<origin_id>'.
-- origin_id IS NOT NULL matters: a CHECK that evaluates to NULL passes, and CONCAT(..., NULL) is NULL.
-- One statement, so chants is never left without the CHECK.
ALTER TABLE chants
  DROP CHECK chk_chants_origin,
  ADD CONSTRAINT chk_chants_origin CHECK (
    (origin_source = 'LOCAL' AND origin_id IS NULL AND chant_uuid LIKE 'local:%')
    OR (origin_source <> 'LOCAL' AND origin_id IS NOT NULL
        AND chant_uuid = CONCAT(LOWER(origin_source), ':', origin_id))),
  MODIFY origin_source varchar(20) NOT NULL DEFAULT 'LOCAL'
    COMMENT 'p_chant_source; LOCAL = made here (chant_uuid local:<uuid>)',
  MODIFY chant_uuid varchar(80) NOT NULL
    COMMENT 'local:<uuid> | <source>:<origin_id>; referenced by lit_part_sources, chant_indices, derived_from_uid';

-- Add the FK only if it is missing. RESTRICT: MySQL rejects CASCADE on a CHECKed column.
SET @add_fk = IF(
  EXISTS (SELECT 1 FROM information_schema.table_constraints WHERE table_schema = DATABASE()
          AND table_name = 'chants' AND constraint_name = 'fk_chants_origin_source'),
  'DO 0',
  'ALTER TABLE chants ADD CONSTRAINT fk_chants_origin_source FOREIGN KEY (origin_source)
     REFERENCES p_chant_source (source_code) ON DELETE RESTRICT ON UPDATE RESTRICT');
PREPARE add_fk FROM @add_fk;
EXECUTE add_fk;
DEALLOCATE PREPARE add_fk;

#!/usr/bin/env python3
"""
2026-12-29: the list of chant sources moves out of CHECK chk_chants_origin into p_chant_source.

1. Create p_chant_source and seed GREGOBASE, LOCAL, AUTH_TEST.
2. Replace chk_chants_origin with a source-independent rule: a LOCAL row is 'local:<uuid>' with
   origin_id NULL; any other row is '<lower(origin_source)>:<origin_id>'.
3. FK chants.origin_source -> p_chant_source (RESTRICT: MySQL rejects CASCADE on a CHECKed column).

Idempotent.

Usage:
    python scripts/migrate_chant_source_2026_12_29.py [--dry-run]
"""
import argparse

from sqlalchemy import text

from liturgio_tools.cli import get_rw_engine

CREATE = """
CREATE TABLE IF NOT EXISTS p_chant_source (
  source_code varchar(20) NOT NULL,
  display_name varchar(100) NOT NULL,
  sort_order int NOT NULL,
  notes text,
  PRIMARY KEY (source_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci"""

SEED = [
    ('GREGOBASE', 'GregoBase', 10, 'Imported from the gregobase_chants staging table by liturgio_tools.chants_import'),
    ('LOCAL', 'Liturgio’s own chants', 20, 'Made here: chant_uuid local:<uuid>, no origin_id'),
    ('AUTH_TEST', 'Access test', 99, 'Throwaway copies, liturgio-tools/scripts/auth_test_rows.py'),
]

# origin_id IS NOT NULL matters: a CHECK that evaluates to NULL passes, and CONCAT(..., NULL) is NULL.
CHECK = ("(origin_source = 'LOCAL' AND origin_id IS NULL AND chant_uuid LIKE 'local:%') "
         "OR (origin_source <> 'LOCAL' AND origin_id IS NOT NULL "
         "AND chant_uuid = CONCAT(LOWER(origin_source), ':', origin_id))")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    with get_rw_engine().connect() as c:
        total = c.execute(text("SELECT COUNT(*) FROM chants")).scalar()
        bad = c.execute(text(f"SELECT chant_uuid, origin_source, origin_id FROM chants "
                             f"WHERE ({CHECK}) IS NOT TRUE")).all()
        sources = c.execute(text("SELECT origin_source, COUNT(*) FROM chants GROUP BY origin_source")).all()
        print(f'{total} chants, {len(bad)} fail the new CHECK; by source: {[tuple(r) for r in sources]}')
        unknown = {s for s, _ in sources} - {s[0] for s in SEED}
        if bad or unknown:
            raise SystemExit(f'fix first: rows {bad[:10]}, sources with no seed row {unknown}')
        if a.dry_run:
            return
        c.execute(text(CREATE))
        for code, name, order, notes in SEED:
            c.execute(text("INSERT INTO p_chant_source (source_code, display_name, sort_order, notes) "
                           "SELECT :c, :n, :o, :t FROM DUAL WHERE NOT EXISTS "
                           "(SELECT 1 FROM p_chant_source WHERE source_code = :c)"),
                      {'c': code, 'n': name, 'o': order, 't': notes})
        c.commit()
        # One statement, so chants is never left without the CHECK.
        c.execute(text(f"ALTER TABLE chants DROP CHECK chk_chants_origin, "
                       f"ADD CONSTRAINT chk_chants_origin CHECK ({CHECK}), "
                       "MODIFY origin_source varchar(20) NOT NULL DEFAULT 'LOCAL' "
                       "COMMENT 'p_chant_source; LOCAL = made here (chant_uuid local:<uuid>)', "
                       "MODIFY chant_uuid varchar(80) NOT NULL "
                       "COMMENT 'local:<uuid> | <source>:<origin_id>; referenced by lit_part_sources, "
                       "chant_indices, derived_from_uid'"))
        if not c.execute(text("SELECT 1 FROM information_schema.table_constraints WHERE table_schema = DATABASE() "
                              "AND table_name = 'chants' AND constraint_name = 'fk_chants_origin_source'")).first():
            c.execute(text("ALTER TABLE chants ADD CONSTRAINT fk_chants_origin_source FOREIGN KEY (origin_source) "
                           "REFERENCES p_chant_source (source_code) ON DELETE RESTRICT ON UPDATE RESTRICT"))
        print('done')


if __name__ == '__main__':
    main()

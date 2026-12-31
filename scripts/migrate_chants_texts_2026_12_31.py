#!/usr/bin/env python3
"""
2026-12-31: gregobase_chants_texts (keyed by gregobase id, GregoBase chants only) ->
chants_texts (keyed by chants.chant_uuid, every chant). Text is rebuilt from `elements`
by liturgio_tools.chants_texts, so the old table is dropped afterwards.

Usage: python scripts/migrate_chants_texts_2026_12_31.py [--execute]
"""
import sys
from sqlalchemy import text
from liturgio_tools.cli import get_rw_engine
from liturgio_tools.chants_texts import sync_texts

DDL = """
CREATE TABLE IF NOT EXISTS chants_texts (
  chant_uuid  VARCHAR(80) CHARACTER SET {cs} COLLATE {co} NOT NULL,
  `text`      MEDIUMTEXT,
  text_decode MEDIUMTEXT,
  PRIMARY KEY (chant_uuid),
  CONSTRAINT fk_ct_chant FOREIGN KEY (chant_uuid) REFERENCES chants (chant_uuid)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
"""

def main():
    ex = '--execute' in sys.argv
    with get_rw_engine().begin() as c:
        cs, co = c.execute(text("SELECT character_set_name, collation_name FROM information_schema.columns "
            "WHERE table_schema='liturgio' AND table_name='chants' AND column_name='chant_uuid'")).one()
        print('chants.chant_uuid', cs, co)
        if not ex:
            print(DDL.format(cs=cs, co=co)); print('dry run'); return
        c.execute(text(DDL.format(cs=cs, co=co)))
    with get_rw_engine().begin() as c:
        print(sync_texts(c))
        n, m = c.execute(text("SELECT (SELECT COUNT(*) FROM chants), (SELECT COUNT(*) FROM chants_texts)")).one()
        print('chants', n, 'chants_texts', m)
        if n != m:
            raise SystemExit('row counts differ; old table kept')
        c.execute(text('DROP TABLE gregobase_chants_texts'))
        print('dropped gregobase_chants_texts')

main()

"""Add p_sources.short_code (citation abbreviation, e.g. GRADUALE -> 'GR').

Used by Assignment Review / Compose for the GABC header's page citation
("GR 123"). NULL means "cite by source_code". Idempotent: the column is added
only if missing, and the seeds only fill NULLs.

Usage: python migrate_p_sources_short_code_2026_12_03.py [--execute]
"""
import argparse
import sys

import keyring
from sqlalchemy import create_engine, text

SEEDS = {
    'GRADUALE': 'GR',
    'GREGORIAN_MISSAL': 'GM',
    'LIBER_HYMNARIUS': 'LH',
    'SAINT_JOSEPH_MISSAL_1961': '61 SJM',   # abbreviation given in its notes
}


def engine():
    pw = keyring.get_password('liturgio-mysql', 'jcost')
    if pw is None:
        sys.exit('no keyring password for jcost')
    return create_engine(f'mysql+mysqlconnector://jcost:{pw}@localhost:3306/liturgio', future=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    args = ap.parse_args()

    with engine().begin() as c:
        has = c.execute(text(
            "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "
            "AND TABLE_NAME='p_sources' AND COLUMN_NAME='short_code'")).scalar()
        print('short_code column exists' if has else 'will ADD short_code varchar(20) NULL AFTER display_name')
        for code, short in SEEDS.items():
            print(f'  {code} -> {short}')
        if not args.execute:
            print('dry run; pass --execute')
            return
        if not has:
            c.execute(text(
                "ALTER TABLE p_sources ADD COLUMN short_code varchar(20) NULL "
                "COMMENT 'Citation abbreviation (GR, GM, LH...); NULL = cite by source_code' "
                "AFTER display_name"))
        for code, short in SEEDS.items():
            c.execute(text("UPDATE p_sources SET short_code=:s WHERE source_code=:c AND short_code IS NULL"),
                      {'s': short, 'c': code})
        print(c.execute(text("SELECT source_code, short_code FROM p_sources WHERE short_code IS NOT NULL")).fetchall())


if __name__ == '__main__':
    main()

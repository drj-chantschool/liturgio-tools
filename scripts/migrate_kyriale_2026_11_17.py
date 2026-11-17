"""Kyriale schema (2026-11-17): kyriale_mass catalogue (uses the existing MASS.ite part_id 62).

Ruled by the user 2026-11-17 (GRADUALE Kyriale intake): Ordinary assignments live in
lit_part_sources on superepochs (one row per chant per rubric scope); the Missae themselves
(number, trope, rubric, which chant fills which part) are catalogued here.

  kyriale_mass       one row per Missa (book, number) - title/rubric, trope, pages, notes
  kyriale_mass_part  one row per chant of a Missa (part, label A/B/C, alt flag, chant, page)

Idempotent. Usage: python migrate_kyriale_2026_11_17.py [--commit]
"""
import sys
sys.path.insert(0, r"C:\Users\johna\liturgio\propers-parser\tools")
from _db import engine
from sqlalchemy import text

DDL = [
    """CREATE TABLE IF NOT EXISTS kyriale_mass (
         kyriale_id     int unsigned NOT NULL AUTO_INCREMENT,
         book           varchar(40)  NOT NULL,
         number         tinyint unsigned NOT NULL COMMENT 'Missa number (I = 1 ... XVIII = 18)',
         title          varchar(200) DEFAULT NULL COMMENT 'printed rubric, e.g. TEMPORE PASCHALI; NULL when none is printed',
         trope          varchar(100) DEFAULT NULL COMMENT 'printed trope name, e.g. Lux et origo',
         page_first     varchar(16)  NOT NULL,
         page_last      varchar(16)  NOT NULL,
         notes          varchar(1000) DEFAULT NULL,
         created_at     timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
         updated_at     timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
         PRIMARY KEY (kyriale_id),
         UNIQUE KEY uq_kyriale_mass (book, number),
         CONSTRAINT fk_kyriale_mass_book FOREIGN KEY (book) REFERENCES p_sources (source_code)
       ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci""",
    """CREATE TABLE IF NOT EXISTS kyriale_mass_part (
         kyriale_id     int unsigned NOT NULL,
         part_id        bigint unsigned NOT NULL,
         chant_uuid     varchar(80) NOT NULL,
         label          varchar(8)  DEFAULT NULL COMMENT 'printed letter of an alternative form (A/B/C)',
         is_alternative tinyint(1)  NOT NULL DEFAULT 0 COMMENT '1 = printed as an alternative (Vel ad libitum, A/B forms)',
         rubric         varchar(300) DEFAULT NULL COMMENT 'rubric printed over this chant only, e.g. PRO DOMINICIS',
         printed_page_num varchar(16) NOT NULL,
         seq            tinyint unsigned NOT NULL COMMENT 'print order within the Missa',
         notes          varchar(500) DEFAULT NULL,
         PRIMARY KEY (kyriale_id, part_id, chant_uuid),
         CONSTRAINT fk_kmp_mass FOREIGN KEY (kyriale_id) REFERENCES kyriale_mass (kyriale_id) ON DELETE CASCADE,
         CONSTRAINT fk_kmp_part FOREIGN KEY (part_id) REFERENCES service_part (part_id)
       ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci""",
]

if __name__ == "__main__":
    commit = "--commit" in sys.argv
    if not commit:
        for s in DDL:
            print(s.strip().splitlines()[0], "...")
        print("dry run; pass --commit")
        sys.exit(0)
    with engine(rw=True).begin() as c:
        for s in DDL:
            c.execute(text(s))
    print("applied")

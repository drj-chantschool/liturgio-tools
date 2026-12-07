"""2026-12-06: jurisdiction tree + EF rank sets.

* p_jurisdiction.parent_code (self FK): UNIVERSAL and EF are roots; US/EU/OSB -> UNIVERSAL;
  new EF-1962, EF-1908 -> EF.  View v_jurisdiction_chain(jurisdiction, ancestor, depth).
* p_lit_rank.rite ('OF' for every existing row; 'EF62' / 'EF08' for the new sets). A resolver
  compares ranks only inside one rite. sort_order bands: OF < 2000, EF62 2000s, EF08 3000s.
* EF62 = 1960 Code of Rubrics classes I-IV; EF08 = the Tridentine rubrics in force in 1908
  (before Divino Afflatu, 1911): Doubles I/II class, Greater Double, Double, Semidouble, Simple,
  privileged/major/minor ferias, vigils and octaves. Assignments of ranks to days come later.
Dry-run unless --execute. Idempotent."""
import argparse, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "propers-parser", "tools"))
from sqlalchemy import text
from _db import engine

JUR = [  # code, name, sort, parent, notes
    ("EF-1962", "Extraordinary Form, 1962 rubrics", 41, "EF", "Classes I-IV (Code of Rubrics 1960; 1962 Missal). Regional EF-1962 variants hang below it."),
    ("EF-1908", "Pre-conciliar calendar, rubrics of 1908", 42, "EF", "Tridentine rubrics before Divino Afflatu (1911): Doubles, Semidoubles, Simples, privileged ferias/vigils/octaves."),
]
PARENTS = {"US": "UNIVERSAL", "EU": "UNIVERSAL", "OSB": "UNIVERSAL"}

# code, name, sort, transferable, impeded, notes
EF62 = [
 ("EF62_I_SUNDAY", "I class Sunday (Advent I, Lent I-IV, Passion, Palm, Easter, Low Sunday, Pentecost)", 2000, 0, 0),
 ("EF62_I_TEMPORAL", "I class privileged temporal day (Christmas, Epiphany, Ascension, Ash Wednesday, Holy Week ferias, Easter/Pentecost Monday-Tuesday)", 2010, 0, 0),
 ("EF62_I_FEAST", "I class feast", 2020, 1, 1),
 ("EF62_I_VIGIL", "I class vigil (Christmas, Pentecost)", 2030, 0, 0),
 ("EF62_II_SUNDAY", "II class Sunday", 2040, 0, 1),
 ("EF62_II_FEAST", "II class feast", 2050, 1, 1),
 ("EF62_II_FERIA", "II class feria (Advent 17-23 Dec)", 2060, 0, 1),
 ("EF62_III_FEAST", "III class feast", 2070, 0, 1),
 ("EF62_III_FERIA", "III class privileged feria (Lent, Advent, Ember days, Rogation Monday)", 2080, 0, 1),
 ("EF62_III_VIGIL", "III class vigil (Epiphany)", 2085, 0, 1),
 ("EF62_IV_FERIA", "IV class feria", 2090, 0, 1),
 ("EF62_COMMEMORATION", "IV class feast / commemoration only", 2095, 0, 1),
]
EF08 = [
 ("EF08_DOUBLE_I_CLASS", "Double of the I class", 3000, 1, 1),
 ("EF08_SUNDAY_I_CLASS", "Privileged Sunday of the I class (Advent I, Lent I-IV, Passion, Palm, Easter, Low Sunday, Pentecost)", 3005, 0, 0),
 ("EF08_FERIA_PRIVILEGED", "Privileged feria (Ash Wednesday, Holy Week, Easter and Pentecost octave days)", 3010, 0, 0),
 ("EF08_OCTAVE_PRIVILEGED", "Privileged octave day (Easter, Pentecost; Epiphany of the 2nd order, Christmas of the 3rd)", 3015, 0, 0),
 ("EF08_VIGIL_PRIVILEGED", "Privileged vigil (Christmas, Epiphany, Pentecost)", 3020, 0, 0),
 ("EF08_DOUBLE_II_CLASS", "Double of the II class", 3030, 1, 1),
 ("EF08_SUNDAY_II_CLASS", "Sunday of the II class (Advent II-IV, Septuagesima-Quinquagesima, Lent V)", 3035, 0, 1),
 ("EF08_DOUBLE_MAJOR", "Greater Double (Duplex majus)", 3050, 0, 1),
 ("EF08_DOUBLE", "Double (Duplex)", 3060, 0, 1),
 ("EF08_SUNDAY_MINOR", "Ordinary Sunday (semidouble)", 3065, 0, 1),
 ("EF08_FERIA_MAJOR", "Greater feria (Advent, Lent, Ember days)", 3070, 0, 1),
 ("EF08_VIGIL_COMMON", "Common vigil", 3075, 0, 1),
 ("EF08_OCTAVE_COMMON", "Common octave day / day within a common octave", 3080, 0, 1),
 ("EF08_SEMIDOUBLE", "Semidouble (Semiduplex)", 3090, 0, 1),
 ("EF08_FERIA_MINOR", "Ordinary feria", 3100, 0, 1),
 ("EF08_SIMPLE", "Simple (Simplex)", 3110, 0, 1),
 ("EF08_COMMEMORATION", "Commemoration only", 3120, 0, 1),
]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--execute", action="store_true"); a = ap.parse_args()
    eng = engine(rw=True) if a.execute else engine()
    def col(c, t, n):
        return c.execute(text("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=:t AND column_name=:n"), dict(t=t, n=n)).scalar()
    with eng.begin() as c:
        steps = []
        if not col(c, "p_jurisdiction", "parent_code"):
            steps.append("ALTER TABLE p_jurisdiction ADD COLUMN parent_code VARCHAR(64) NULL AFTER display_name, ADD CONSTRAINT fk_jurisdiction_parent FOREIGN KEY (parent_code) REFERENCES p_jurisdiction (jurisdiction_code)")
        if not col(c, "p_lit_rank", "rite"):
            steps.append("ALTER TABLE p_lit_rank ADD COLUMN rite VARCHAR(8) NOT NULL DEFAULT 'OF' AFTER rank_code")
        for s in steps:
            print(s[:110]); 
            if a.execute: c.execute(text(s))
        for code, name, so, parent, notes in JUR:
            print("jurisdiction", code, "<-", parent)
            if a.execute:
                c.execute(text("INSERT IGNORE INTO p_jurisdiction (jurisdiction_code, display_name, sort_order, is_active, notes) VALUES (:c,:n,:s,1,:t)"), dict(c=code, n=name, s=so, t=notes))
        if a.execute or col(c, "p_jurisdiction", "parent_code"):
            for code, par in {**PARENTS, **{j[0]: j[3] for j in JUR}}.items():
                print("parent", code, "->", par)
                if a.execute:
                    c.execute(text("UPDATE p_jurisdiction SET parent_code=:p WHERE jurisdiction_code=:c AND parent_code IS NULL"), dict(c=code, p=par))
        for rite, rows in (("EF62", EF62), ("EF08", EF08)):
            for code, name, so, tr, imp in rows:
                print("rank", rite, code, so)
                if a.execute:
                    c.execute(text("INSERT IGNORE INTO p_lit_rank (rank_code, rite, display_name, sort_order, can_be_transferred, can_be_impeded, is_active, notes) VALUES (:c,:r,:n,:s,:t,:i,1,:x)"),
                              dict(c=code, r=rite, n=name, s=so, t=tr, i=imp, x="Draft rank set, 2026-12-06; assignment to days at the EF calendar step."))
        if a.execute:
            c.execute(text("""CREATE OR REPLACE VIEW v_jurisdiction_chain AS
              WITH RECURSIVE ch (jurisdiction, ancestor, depth) AS (
                SELECT jurisdiction_code, jurisdiction_code, 0 FROM p_jurisdiction
                UNION ALL
                SELECT ch.jurisdiction, j.parent_code, ch.depth + 1 FROM ch
                JOIN p_jurisdiction j ON j.jurisdiction_code = ch.ancestor WHERE j.parent_code IS NOT NULL)
              SELECT jurisdiction, ancestor, depth FROM ch"""))
            print(c.execute(text("SELECT GROUP_CONCAT(CONCAT(ancestor,':',depth) ORDER BY depth) FROM v_jurisdiction_chain WHERE jurisdiction='EF-1908'")).scalar())
    print("executed" if a.execute else "dry-run (no changes)")


if __name__ == "__main__":
    main()

"""Add chants.derived_from_text_id and backfill it (2026-12-10).

``derived_from_text_id`` is the ``lit_part_sources`` row whose vernacular text a
translated chant sets. Rule: that row's ``translation_source_code`` equals the
chant's own ``translation_source_code`` (enforced by the API on insert and checked
here; a cross-table CHECK is not possible in MySQL).

Backfill, for chants with a translation_source_code and no derived_from_text_id:

1. Candidates by slot (``traced``):
   - lps rows that point at the chant itself with the same translation source;
   - lps rows that point at the chant (e.g. GNM1 copies) or at its
     ``derived_from_uid`` (the Latin), then every row on the same
     ``lit_epoch_slug`` + ``part_id`` with the chant's translation source.
   The candidate whose vernacular_text best matches the chant's lyrics wins,
   if its score >= SLOT_MIN.
2. Otherwise, or if the slot match is weak (< STRONG) and a text elsewhere
   scores >= INFER_MIN and beats it by 0.1, ``inferred``: best text match among all lps rows with that
   translation source (same office part first), if score >= INFER_MIN.
3. Otherwise left NULL and reported.

Idempotent: re-running adds nothing new and only fills NULLs.

    python scripts/migrate_chants_derived_from_text_id_2026_12_10.py            # dry run
    python scripts/migrate_chants_derived_from_text_id_2026_12_10.py --execute
    python scripts/migrate_chants_derived_from_text_id_2026_12_10.py --execute --do   # DO copy (DDL only + backfill)
"""
from __future__ import annotations

import argparse
import collections
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import keyring
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'gabc-tools'))
from gabc_tools.elements import elements_gabc_body, load_elements  # noqa: E402

SLOT_MIN = 0.60
INFER_MIN = 0.75
# Chants whose translation_source_code looks wrong: left NULL, raised in intake_queue.
HOLD = {
    # labeled GREGORIAN_MISSAL p.180, but sets the ICEL text (lps 150), not the GM one (lps 2245)
    'local:571ad941-2e0e-485e-b92e-33e97f6148a3',
}
STRONG = 0.90   # slot matches below this are re-checked against all same-source texts


def engine(do: bool):
    if do:
        pw = keyring.get_password('liturgio-mysql-do', 'doadmin')
        host = 'db-mysql-nyc3-73323-do-user-34645648-0.d.db.ondigitalocean.com:25060'
        return create_engine(f'mysql+mysqlconnector://doadmin:{pw}@{host}/liturgio', future=True,
                             connect_args={'ssl_ca': str(ROOT / 'ca-certificate.crt')})
    pw = keyring.get_password('liturgio-mysql', 'jcost')
    return create_engine(f'mysql+mysqlconnector://jcost:{pw}@localhost:3306/liturgio', future=True)


def norm(s: str | None) -> str:
    s = (s or '').lower().replace('’', "'")
    return ' '.join(re.sub(r'[^a-z\s]', ' ', s).split())


def lyrics(elements) -> str:
    body = elements_gabc_body(load_elements(elements))
    return norm(re.sub(r'\([^)]*\)|\{[^}]*\}|<[^>]*>', '', body))


def score(a: str, b: str) -> float:
    """Half overall ratio, half coverage of the shorter string."""
    if not a or not b:
        return 0.0
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    cover = sum(m.size for m in SequenceMatcher(None, short, long_, autojunk=False).get_matching_blocks())
    return 0.5 * SequenceMatcher(None, a, b, autojunk=False).ratio() + 0.5 * cover / len(short)


def best_of(lyr: str, rows: list, prefilter: int | None = None):
    if prefilter and len(rows) > prefilter:
        toks = set(lyr.split())
        rows = sorted(rows, key=lambda r: -len(toks & r['_toks']))[:prefilter]
    return max(((score(lyr, r['_vern']), r) for r in rows),
               key=lambda t: (t[0], -t[1]['text_id']), default=(0.0, None))


def ensure_schema(conn) -> None:
    cols = conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = 'chants' AND column_name = 'derived_from_text_id'")).scalar()
    if not cols:
        print('DDL: ADD COLUMN chants.derived_from_text_id + FK fk_chants_derived_text')
        conn.execute(text("""
            ALTER TABLE chants
              ADD COLUMN derived_from_text_id bigint unsigned DEFAULT NULL
                COMMENT 'lit_part_sources row whose vernacular text this chant sets; same translation_source_code as the chant'
                AFTER derived_from_uid,
              ADD KEY idx_chants_derived_text (derived_from_text_id),
              ADD CONSTRAINT fk_chants_derived_text FOREIGN KEY (derived_from_text_id)
                REFERENCES lit_part_sources (text_id) ON DELETE SET NULL ON UPDATE CASCADE
        """))
    else:
        print('DDL: column already present')


def plan(conn, has_col: bool):
    unset = 'AND derived_from_text_id IS NULL' if has_col else ''
    chants = conn.execute(text(f"""
        SELECT chant_uuid, translation_source_code AS tsc, derived_from_uid, office_part, elements
        FROM chants
        WHERE translation_source_code IS NOT NULL {unset}
    """)).mappings().fetchall()
    lps = conn.execute(text("""
        SELECT l.text_id, l.lit_epoch_slug, l.part_id, sp.part_code,
               l.translation_source_code AS tsc, l.chant_uuid, l.vernacular_text
        FROM lit_part_sources l JOIN service_part sp ON sp.part_id = l.part_id
    """)).mappings().fetchall()

    by_chant, by_slot, by_tsc = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    for r in lps:
        r = dict(r)
        if r['chant_uuid']:
            by_chant[r['chant_uuid']].append(r)
        if r['tsc'] and r['vernacular_text']:
            r['_vern'] = norm(r['vernacular_text'])
            r['_toks'] = set(r['_vern'].split())
            by_slot[(r['lit_epoch_slug'], r['part_id'], r['tsc'])].append(r)
            by_tsc[r['tsc']].append(r)

    results = []
    for ch in chants:
        lyr = lyrics(ch['elements'])
        cands = {}
        for r in by_chant.get(ch['chant_uuid'], []):
            if r['tsc'] == ch['tsc'] and r['vernacular_text']:
                cands[r['text_id']] = by_slot_row(by_slot, r)
        for src in (ch['chant_uuid'], ch['derived_from_uid']):
            for r in by_chant.get(src, []) if src else []:
                for s in by_slot.get((r['lit_epoch_slug'], r['part_id'], ch['tsc']), []):
                    cands.setdefault(s['text_id'], s)
        method, sc, row = None, 0.0, None
        if cands:
            sc, row = best_of(lyr, list(cands.values()))
            method = 'traced' if sc >= SLOT_MIN else None
        if (method is None or sc < STRONG) and by_tsc.get(ch['tsc']):
            pool = [r for r in by_tsc[ch['tsc']] if r['part_code'] == ch['office_part']] or by_tsc[ch['tsc']]
            gsc, grow = best_of(lyr, pool, prefilter=60)
            # a weak slot match yields to a clearly better text elsewhere
            if gsc >= INFER_MIN and (method is None or gsc > sc + 0.1):
                method, sc, row = 'inferred', gsc, grow
            elif not cands:
                sc, row = gsc, grow
        if ch['chant_uuid'] in HOLD:
            method = None
        results.append({'chant_uuid': ch['chant_uuid'], 'tsc': ch['tsc'], 'method': method,
                        'score': round(sc, 3), 'text_id': row['text_id'] if row else None,
                        'slug': row['lit_epoch_slug'] if row else None, 'lyrics': lyr[:60],
                        'ncands': len(cands)})
    return results


def by_slot_row(by_slot, r):
    for s in by_slot.get((r['lit_epoch_slug'], r['part_id'], r['tsc']), []):
        if s['text_id'] == r['text_id']:
            return s
    raise KeyError(r['text_id'])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--do', action='store_true', help='run against the DigitalOcean copy')
    args = ap.parse_args()

    eng = engine(args.do)
    with eng.begin() as conn:
        if args.execute:
            ensure_schema(conn)
        has_col = conn.execute(text(
            "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE() "
            "AND table_name = 'chants' AND column_name = 'derived_from_text_id'")).scalar()
        results = plan(conn, bool(has_col))

        cnt = collections.Counter((r['tsc'], r['method'] or 'unresolved') for r in results)
        for k, v in sorted(cnt.items()):
            print(f'  {k[0]:<26} {k[1]:<10} {v}')
        print('Unresolved (no same-source text row good enough):')
        for r in results:
            if not r['method']:
                best = f"best {r['score']} text_id {r['text_id']} ({r['slug']})" if r['text_id'] else 'no rows for this source'
                print(f"  {r['chant_uuid']} {r['tsc']}: {r['lyrics']!r} — {best}")

        todo = [r for r in results if r['method']]
        if args.execute:
            for r in todo:
                conn.execute(text("""
                    UPDATE chants c JOIN lit_part_sources l ON l.text_id = :tid
                    SET c.derived_from_text_id = l.text_id
                    WHERE c.chant_uuid = :uuid AND c.derived_from_text_id IS NULL
                      AND l.translation_source_code = c.translation_source_code
                """), {'tid': r['text_id'], 'uuid': r['chant_uuid']})
            bad = conn.execute(text("""
                SELECT COUNT(*) FROM chants c JOIN lit_part_sources l ON l.text_id = c.derived_from_text_id
                WHERE NOT (l.translation_source_code <=> c.translation_source_code)
            """)).scalar()
            if bad:
                raise SystemExit(f'{bad} chants point at a text of another translation source; rolled back')
            print(f'Updated {len(todo)} chants.')
        else:
            print(f'Dry run: would set {len(todo)} chants. Re-run with --execute.')


if __name__ == '__main__':
    main()

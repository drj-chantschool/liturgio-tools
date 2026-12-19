"""
Mirror GregoBase into ``gregobase_chants`` from its open data (no HTML scraping).

Since 2026-12-13 GregoBase publishes everything we need (upstream PR #37):

- a nightly export, ``/downloads/gregobase.json.gz`` (its SHA-256 is listed in
  ``/downloads/index.json``), with every chant, including duplicates, as the same
  record the API serves;
- a read-only JSON API, ``/api`` (spec: ``api/openapi.yaml`` in
  gregorio-project/GregoBase): ``/chants/{id}`` for one chant and
  ``/changes?since=`` for the chants changed since a date.

Every column of ``gregobase_chants`` comes straight from those records, including
``initial`` and ``tex_verses``, which the old scraper could never see.

Modes (dry run unless ``--execute``):

    python gregobase_api_sync.py --dump         full reconcile from the nightly export
    python gregobase_api_sync.py                incremental: /changes since our newest last_change
    python gregobase_api_sync.py --since 2026-12-01
    python gregobase_api_sync.py --ids 889,2120

``--dump`` also retires local ids that are no longer upstream (``duplicateof = -1``, the
old scraper's convention for a chant GregoBase removed). The incremental mode notices a
removal when the API answers 404 (or 410 Gone) for an id the change feed lists.

Row shape (kept identical to what the old scraper wrote, so unchanged chants keep their
``chants.origin_hash``):

- ``gabc``: a "string" chant is stored as its plain score body (the text after the last
  ``%%``; any header the transcriber typed goes to ``headers``); a "list" chant as GregoBase
  stores it, a JSON array of ``[type, content]`` elements (TeX elements included).
- ``headers``: ``name`` / ``office-part`` / ``mode`` / ``book`` / ``transcriber`` /
  ``commentary`` lines built from the metadata, as GregoBase's former download header was,
  then the transcriber's own header if the score has one.
- GregoBase withholds the GABC of copyrighted chants (null in the API and the export). We
  set ``copyrighted = 1`` but keep whatever gabc / verses we already hold, and report them.
- ``tex_verses_pdf`` is never touched.

After an ``--execute``, run ``python -m liturgio_tools.chants_import`` (dry run, then
``--execute``) to bring the changes into ``chants``.
"""
from __future__ import annotations

import argparse
import getpass
import gzip
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone

import requests
from sqlalchemy import create_engine, text

BASE = "https://gregobase.net"
API = f"{BASE}/api"
UA = {"User-Agent": "liturgio-gregobase-sync/0.2 (open-data client; rate-limited)"}
SLEEP_SECONDS = 0.35
TIMEOUT_SECONDS = 60

# Columns this sync owns. tex_verses_pdf is deliberately absent.
SYNC_COLS = ['cantusid', 'version', 'incipit', 'initial', 'office-part', 'mode', 'mode_var',
             'transcriber', 'commentary', 'headers', 'gabc', 'gabc_verses', 'tex_verses',
             'remarks', 'copyrighted', 'duplicateof', 'last_change']
# Withheld upstream for copyrighted chants: never overwritten with NULL for those.
WITHHELD_COLS = {'gabc', 'gabc_verses', 'tex_verses'}

_session = requests.Session()
_session.headers.update(UA)


def http_get(url: str, ok404: bool = False) -> requests.Response | None:
    for attempt in range(4):
        try:
            r = _session.get(url, timeout=TIMEOUT_SECONDS)
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
            continue
        time.sleep(SLEEP_SECONDS)
        if ok404 and r.status_code in (404, 410):
            return None
        if r.status_code >= 500 and attempt < 3:
            time.sleep(2 ** attempt)
            continue
        r.raise_for_status()
        return r
    return None


# ----------------------------------------------------------------- record -> row

def _str(v) -> str | None:
    """GregoBase's gb_str_or_null, plus: whitespace-only is empty (mode_var ' ' exists)."""
    if v is None:
        return None
    v = str(v)
    return v if v.strip() else None


def build_headers(rec: dict, usage_labels: dict[str, str], transcriber_header: str = '') -> str:
    lines = [f"name:{rec['incipit']};"]
    if rec.get('usage'):
        lines.append(f"office-part:{usage_labels.get(rec['usage'], rec['usage'])};")
    if _str(rec.get('mode')):
        lines.append(f"mode:{rec['mode']};")
    book = ' & '.join(f"{s['title']}, {s['year']}, p. {s['page']}"
                      for s in rec.get('sources') or [] if s.get('title'))
    if book:
        lines.append(f"book:{book};")
    if _str(rec.get('transcriber')):
        lines.append(f"transcriber:{rec['transcriber']};")
    if _str(rec.get('commentary')):
        lines.append(f"commentary:{rec['commentary']};")
    out = '\n'.join(lines)
    if transcriber_header.strip():
        out += '\n' + transcriber_header.strip()
    return out


def record_to_row(rec: dict, usage_labels: dict[str, str]) -> dict:
    """A ``gregobase_chants`` row from an API / export chant record."""
    gabc = None
    transcriber_header = ''
    g = rec.get('gabc')
    if g and g.get('elements'):
        if g.get('storage') == 'list':
            gabc = json.dumps([[e['type'], e['content']] for e in g['elements']], ensure_ascii=False)
            first = next((e['content'] for e in g['elements'] if e['type'] == 'gabc'), '')
            if '%%' in first:
                transcriber_header = first.rsplit('%%', 1)[0]
        else:
            content = g['elements'][0]['content']
            if '%%' in content:
                transcriber_header, content = content.rsplit('%%', 1)
            gabc = content.strip() or None
    last = rec.get('last_change')
    return {
        'id': int(rec['id']),
        'cantusid': _str(rec.get('cantus_id')),
        'version': _str(rec.get('version')),
        'incipit': rec.get('incipit') or '',  # empty = stub; chants_import skips those
        'initial': int(rec.get('initial') if rec.get('initial') is not None else 1),
        'office-part': _str(rec.get('usage')),
        'mode': _str(rec.get('mode')),
        'mode_var': _str(rec.get('mode_var')),
        'transcriber': _str(rec.get('transcriber')),
        'commentary': _str(rec.get('commentary')),
        'headers': build_headers(rec, usage_labels, transcriber_header),
        'gabc': gabc,
        'gabc_verses': _str(rec.get('gabc_verses')),
        'tex_verses': _str(rec.get('tex_verses')),
        'remarks': _str(rec.get('remarks')),
        'copyrighted': int(bool(rec.get('copyrighted'))),
        'duplicateof': int(rec['duplicate_of']) if rec.get('duplicate_of') else None,
        'last_change': (datetime.strptime(last, '%Y-%m-%dT%H:%M:%SZ') if last else None),
    }


def _norm(col: str, v):
    """Compare values the way MySQL will store them (CRLF kept, ints as ints)."""
    if v is None:
        return None
    if col in ('initial', 'copyrighted', 'duplicateof'):
        return int(v)
    if col == 'last_change':
        return v.replace(tzinfo=None, microsecond=0) if isinstance(v, datetime) else v
    return str(v)


def diff_row(new: dict, old: dict | None) -> dict:
    """Columns to write: {col: value}. Empty if nothing changed."""
    changes = {}
    for col in SYNC_COLS:
        val = new[col]
        if old is not None and new['copyrighted'] and col in WITHHELD_COLS and val is None:
            continue  # GregoBase withholds it; keep ours
        if old is None or _norm(col, val) != _norm(col, old.get(col)):
            changes[col] = val
    return changes


# ----------------------------------------------------------------- sources of records

def load_dump() -> tuple[dict[int, dict], dict[str, str], str]:
    index = http_get(f"{BASE}/downloads/index.json").json()
    entry = next(f for f in index['files'] if f['path'] == 'gregobase.json.gz')
    blob = http_get(f"{BASE}/downloads/gregobase.json.gz").content
    digest = hashlib.sha256(blob).hexdigest()
    if digest != entry['sha256']:
        sys.exit(f"gregobase.json.gz: SHA-256 {digest} != index.json's {entry['sha256']}")
    data = json.loads(gzip.decompress(blob).decode('utf-8'))
    labels = {u['code']: u['label'] for u in data['usages']}
    return {int(c['id']): c for c in data['chants']}, labels, data['generated']


def fetch_usage_labels() -> dict[str, str]:
    return {u['code']: u['label'] for u in http_get(f"{API}/usages").json()['items']}


def changed_ids_since(since: str) -> list[int]:
    ids: list[int] = []
    url = f"{API}/changes?since={since}&limit=5000"
    while url:
        page = http_get(url).json()
        ids += [int(it['chant_id']) for it in page['items']]
        url = page.get('next')
    return sorted(set(ids))


def fetch_records(ids: list[int]) -> tuple[dict[int, dict], list[int]]:
    """API records of ``ids``; the second list holds the ids GregoBase answers 404 for."""
    recs, missing = {}, []
    for n, i in enumerate(ids, 1):
        r = http_get(f"{API}/chants/{i}", ok404=True)
        if r is None:
            missing.append(i)
        else:
            recs[i] = r.json()
        if n % 50 == 0:
            print(f"  fetched {n}/{len(ids)}")
    return recs, missing


# ----------------------------------------------------------------- database

def get_engine(user: str):
    import keyring
    password = keyring.get_password('liturgio-mysql', user)
    if password is None:
        password = getpass.getpass(f"MySQL password for {user}@localhost/liturgio: ")
        keyring.set_password('liturgio-mysql', user, password)
    return create_engine(f"mysql+mysqlconnector://{user}:{password}@localhost:3306/liturgio", future=True)


def has_last_change_column(conn) -> bool:
    """True if gregobase_chants already has the last_change column."""
    cols = {r[0] for r in conn.execute(text("SHOW COLUMNS FROM gregobase_chants"))}
    return 'last_change' in cols


def add_last_change_column(conn):
    conn.execute(text("ALTER TABLE gregobase_chants ADD COLUMN last_change DATETIME NULL "
                      "COMMENT 'GregoBase time of the latest change (UTC), from its open data'"))


def referenced_ids(conn) -> set[int]:
    """gregobase ids that something in liturgio links to (lps, chant_indices)."""
    q = text("""
        SELECT CAST(ch.origin_id AS UNSIGNED) FROM chants ch
        WHERE ch.origin_source = 'GREGOBASE' AND (
            EXISTS (SELECT 1 FROM lit_part_sources l WHERE l.chant_uuid = ch.chant_uuid)
            OR EXISTS (SELECT 1 FROM chant_indices ci WHERE ci.chant_uuid = ch.chant_uuid))
    """)
    return {int(r[0]) for r in conn.execute(q)}


# ----------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--dump', action='store_true', help='full reconcile from the nightly export')
    mode.add_argument('--since', help='incremental from this date (ISO 8601 or Unix time)')
    mode.add_argument('--ids', type=lambda s: [int(x) for x in s.split(',') if x.strip()],
                      help='comma-separated chant ids to fetch from the API')
    ap.add_argument('--execute', action='store_true', help='write (default: dry run)')
    ap.add_argument('--user', default=getpass.getuser())
    ap.add_argument('--show', type=int, default=15, help='example ids listed per column')
    a = ap.parse_args(argv)

    engine = get_engine(a.user)
    with engine.connect() as conn:
        has_lc = has_last_change_column(conn)
        sel = ', '.join(f'`{c}`' for c in ['id'] + SYNC_COLS if c != 'last_change' or has_lc)
        local = {r['id']: dict(r) for r in conn.execute(text(f"SELECT {sel} FROM gregobase_chants")).mappings()}
        used = referenced_ids(conn)
        newest = conn.execute(text("SELECT MAX(last_change) FROM gregobase_chants")).scalar() if has_lc else None

    retire: list[int] = []
    if a.dump:
        records, labels, generated = load_dump()
        print(f"nightly export of {generated}: {len(records)} chants")
        retire = sorted(i for i in set(local) - set(records) if local[i].get('duplicateof') != -1)
    else:
        if a.ids:
            ids = sorted(set(a.ids))
        else:
            since = a.since or (newest.strftime('%Y-%m-%dT%H:%M:%SZ') if newest else None)
            if not since:
                sys.exit("No last_change stored yet: run --dump first (or pass --since).")
            ids = changed_ids_since(since)
            print(f"{len(ids)} chant(s) changed since {since}")
        labels = fetch_usage_labels()
        records, missing = fetch_records(ids)
        retire = [i for i in missing if i in local and local[i].get('duplicateof') != -1]

    inserts, updates = [], []
    by_col: Counter = Counter()
    examples: dict[str, list[int]] = {}
    kept_withheld = []
    for i, rec in sorted(records.items()):
        row = record_to_row(rec, labels)
        old = local.get(i)
        ch = diff_row(row, old)
        if not has_lc:
            ch.pop('last_change', None)
        if old is not None and row['copyrighted'] and any(old.get(c) for c in WITHHELD_COLS):
            kept_withheld.append(i)
        if not ch:
            continue
        if old is None:
            inserts.append(row)
        else:
            updates.append((i, ch))
            for col in ch:
                if col == 'last_change' and old.get('last_change') is None:
                    continue  # first fill, not a change
                by_col[col] += 1
                examples.setdefault(col, []).append(i)

    print(f"\n{'EXECUTE' if a.execute else 'DRY RUN'}: {len(inserts)} new, {len(updates)} updated, "
          f"{len(retire)} retired (no longer upstream), {len(records) - len(inserts) - len(updates)} unchanged")
    if inserts:
        print(f"  new ids: {[r['id'] for r in inserts][:a.show]}{' ...' if len(inserts) > a.show else ''}")
    for col, n in by_col.most_common():
        print(f"  {col:12} {n:6}  e.g. {examples[col][:a.show]}")
    if retire:
        print(f"  retired: {retire}")
    touched_used = sorted(used & ({i for i, _ in updates} | set(retire)))
    if touched_used:
        print(f"\n{len(touched_used)} changed/retired chant(s) are linked from lit_part_sources/chant_indices: "
              f"{touched_used[:60]}{' ...' if len(touched_used) > 60 else ''}")
    newly_dup = sorted(i for i, ch in updates if ch.get('duplicateof') and i in used)
    if newly_dup:
        print(f"  ... of which now marked duplicates upstream: "
              f"{[(i, records[i]['duplicate_of']) for i in newly_dup]}")
    if kept_withheld:
        print(f"\n{len(kept_withheld)} copyrighted chant(s) whose GABC GregoBase withholds; kept our copy: "
              f"{kept_withheld[:40]}")

    if not a.execute:
        print("\nDry run: nothing written. Re-run with --execute.")
        return

    with engine.begin() as conn:
        if not has_lc:
            add_last_change_column(conn)
            # Columns were compared without last_change: write it for every record now.
            for i, rec in records.items():
                if i in local:
                    lc = record_to_row(rec, labels)['last_change']
                    if lc is not None:
                        conn.execute(text("UPDATE gregobase_chants SET last_change = :v WHERE id = :i"),
                                     {'v': lc, 'i': i})
        cols = ['id'] + SYNC_COLS
        ins = text(f"INSERT INTO gregobase_chants ({', '.join(f'`{c}`' for c in cols)}) "
                   f"VALUES ({', '.join(':' + c.replace('-', '_') for c in cols)})")
        for row in inserts:
            conn.execute(ins, {k.replace('-', '_'): v for k, v in row.items()})
        for i, ch in updates:
            sets = ', '.join(f"`{c}` = :{c.replace('-', '_')}" for c in ch)
            conn.execute(text(f"UPDATE gregobase_chants SET {sets} WHERE id = :id"),
                         {**{c.replace('-', '_'): v for c, v in ch.items()}, 'id': i})
        for i in retire:
            conn.execute(text("UPDATE gregobase_chants SET duplicateof = -1 WHERE id = :i"), {'i': i})
    print("\nWritten. Next: python -m liturgio_tools.chants_import (dry run, then --execute).")


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""
Keep ``chants_texts`` (plain text of every chant, for search and matching) in step with ``chants``.

One row per chant, keyed by ``chant_uuid`` (GregoBase and local chants alike), built from the
chant's ``elements``: the syllable text of every ``gabc`` element, verses included.

* ``text``        — accents and case kept, liturgical markers (``*``, ``R/``, ``E u o u a e``...) removed
* ``text_decode`` — ASCII-folded, one capital per word's first letter only (what searches match against)

``chants_import`` calls :func:`sync_texts` after every import. Run this on its own after editing
local chants (or after changing the filters below, which rewrites every row that differs).

Usage:
    python -m liturgio_tools.chants_texts [--execute] [--ids gregobase:123 local:abc]
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import sys

from gabc_tools.elements import elements_gabc_body
from sqlalchemy import text
from unidecode import unidecode

_SYLLABLE = re.compile(r'((?:[^()]|(?:<v>[()]</v>))*)\((.*?)\)')
_SPECS = re.compile(r"((R|V)/\s*\.?)|\*|(E u o u a e\s*\.?)|~|i\s*j\s*\.?|(\\greheightstar)|'")
_SPECS_TEXT = re.compile(r"((R|V)/\s*\.?)|\*|(E\s+u\s+o\s+u\s+a\s+e\s*\.?)|~|i\s*j\s*\.?|(\\greheightstar)|'")


def _compose(*fs):
    return functools.reduce(lambda f, g: (lambda x: f(g(x))), fs)


def _fix_spaces(s: str) -> str:
    return re.sub(r'^\s*', '', re.sub(r'\s+', ' ', s))


def _fix_caps(s: str) -> str:
    return ' '.join(w[0] + w[1:].lower() for w in s.split(' ') if len(w))


def _strip_colons(s: str) -> str:
    return s.replace(':', '')


def _strip_html(s: str) -> str:
    return re.sub(r'<[^>]*>', '', s)


def _strip_braces(s: str) -> str:
    return re.sub(r'{|}', '', s)


_decode = _compose(unidecode, _fix_spaces, _fix_caps, lambda s: _SPECS.sub('', s),
                   _strip_braces, _strip_html, _strip_colons)
_plain = _compose(_fix_spaces, lambda s: _SPECS_TEXT.sub('', s),
                  _strip_braces, _strip_html, _strip_colons)


def raw_text(elements: list) -> str:
    """The syllable text under the notes, all verses, before any filtering."""
    body = elements_gabc_body(elements).strip()
    return ''.join(syl for syl, _ in _SYLLABLE.findall(body))


def build_texts(elements: list) -> tuple[str, str]:
    """``(text, text_decode)`` for a chant's ``elements``."""
    raw = raw_text(elements)
    return _plain(raw).strip(), _decode(raw).strip()


_UPSERT = text(
    'INSERT INTO chants_texts (chant_uuid, text, text_decode) VALUES (:u, :t, :d) '
    'ON DUPLICATE KEY UPDATE text = VALUES(text), text_decode = VALUES(text_decode)')


def sync_texts(conn, uuids: list[str] | None = None, execute: bool = True) -> dict:
    """Insert missing rows and rewrite changed ones; delete nothing (FK cascade handles removed chants)."""
    where = ''
    params: dict = {}
    if uuids:
        where = 'WHERE c.chant_uuid IN (' + ','.join(f':u{i}' for i in range(len(uuids))) + ')'
        params = {f'u{i}': u for i, u in enumerate(uuids)}
    rows = conn.execute(text(
        'SELECT c.chant_uuid, c.elements, t.text AS t, t.text_decode AS d, (t.chant_uuid IS NULL) AS missing '
        f'FROM chants c LEFT JOIN chants_texts t ON t.chant_uuid = c.chant_uuid {where}'), params).mappings().all()
    stats = {'inserted': 0, 'updated': 0, 'unchanged': 0, 'failed': 0}
    batch = []
    for r in rows:
        try:
            el = r['elements']
            t, d = build_texts(json.loads(el) if isinstance(el, (str, bytes)) else el)
        except Exception as e:  # a malformed score must not stop the rest
            print(f"  text failed for {r['chant_uuid']}: {e}", file=sys.stderr)
            stats['failed'] += 1
            continue
        if r['missing']:
            stats['inserted'] += 1
        elif (r['t'] or '') != t or (r['d'] or '') != d:
            stats['updated'] += 1
        else:
            stats['unchanged'] += 1
            continue
        batch.append({'u': r['chant_uuid'], 't': t, 'd': d})
    if execute:
        for i in range(0, len(batch), 500):
            conn.execute(_UPSERT, batch[i:i + 500])
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--execute', action='store_true', help='write (default: dry run)')
    ap.add_argument('--ids', nargs='+', help='limit to these chant_uuids')
    a = ap.parse_args(argv)
    from liturgio_tools.cli import get_rw_engine
    with get_rw_engine().begin() as conn:
        print(sync_texts(conn, a.ids, execute=a.execute))
    if not a.execute:
        print('dry run; pass --execute to write')


if __name__ == '__main__':
    sys.exit(main())

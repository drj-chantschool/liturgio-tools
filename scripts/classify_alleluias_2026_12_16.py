"""Group the Graduale Romanum Alleluias (GRADUALE 1974 and GR08 1908) by the melody of the "Alleluia" itself.

One-off: fills `alleluia_classification` (one row per chant), which the
liturgio-api admin page /alleluias reads. Re-running rebuilds the table.

Scope: chants either book's index lists as alleluias, plus those on either
book's al/al1 lit_part_sources rows. Editions of one chant (same chant_group)
are always put in the same class, so the page can list a chant group once.

What is compared: the notes before the verse (the Alleluia and its jubilus),
as scale degrees relative to do, so the clef does not matter. Ignored: rhythmic
signs, neume spacing, barlines, liquescence and other note shapes, rubrics.
Chants of one mode whose note sequences are at least THRESHOLD alike share a
class. In the 2026-12-16 data every pair is either at least 0.91 alike or at
most ~0.69, so the threshold is not delicate.

Usage:  python classify_alleluias_2026_12_16.py [--execute]   (dry run prints the classes)
"""
import argparse
import itertools
import re
import sys
from collections import defaultdict

import keyring
from sqlalchemy import create_engine, text

from gabc_tools.elements import elements_gabc_body, load_elements

THRESHOLD = 0.90

CHANTS_SQL = """
    SELECT c.chant_uuid, c.chant_group_id, c.incipit, c.mode, c.elements,
           (SELECT MIN(CAST(i.page AS UNSIGNED)) FROM chant_indices i
             WHERE i.book = 'GRADUALE' AND i.section_type = 'alleluia'
               AND i.chant_uuid = c.chant_uuid) AS gr_page,
           (SELECT MIN(CAST(i.page AS UNSIGNED)) FROM chant_indices i
             WHERE i.book = 'GR08' AND i.section_type = 'alleluia'
               AND i.chant_uuid = c.chant_uuid) AS gr08_page
    FROM chants c
    WHERE c.chant_uuid IN (
        SELECT chant_uuid FROM chant_indices
         WHERE book IN ('GRADUALE', 'GR08') AND section_type = 'alleluia' AND chant_uuid IS NOT NULL
        UNION
        SELECT l.chant_uuid FROM lit_part_sources l JOIN service_part s ON s.part_id = l.part_id
         WHERE l.book IN ('GRADUALE', 'GR08') AND s.part_code IN ('al', 'al1')
           AND l.chant_uuid IS NOT NULL)
"""


def book_order(c):
    """1974 page order first, then chants only the 1908 book has."""
    return (c['gr_page'] or 10 ** 6, c['gr08_page'] or 10 ** 6, c['incipit'])


DDL = """
    CREATE TABLE IF NOT EXISTS alleluia_classification (
        chant_uuid     VARCHAR(80)       NOT NULL,
        mode           VARCHAR(8)        NOT NULL,
        class_num      SMALLINT UNSIGNED NOT NULL,   -- 1.. within the mode, largest class first
        class_label    VARCHAR(256)      NOT NULL,   -- incipit of the class's first chant in the GR
        is_exact       TINYINT UNSIGNED  NOT NULL,   -- 1 = same notes as the class's first chant
        alleluia_notes VARCHAR(1024)     NOT NULL,   -- compared pitches, degrees from do
        alleluia_gabc  TEXT              NOT NULL,   -- the Alleluia alone, for display
        PRIMARY KEY (chant_uuid),
        KEY idx_alleluia_class (mode, class_num),
        CONSTRAINT fk_alleluia_class_chant FOREIGN KEY (chant_uuid)
            REFERENCES chants (chant_uuid) ON DELETE CASCADE ON UPDATE CASCADE
    )
"""

VERSE_START = re.compile(r'<sp>\s*V/\s*</sp>|℣|\(Z?::\)')


def alleluia_part(body):
    """The GABC before the verse, closed with a double bar."""
    m = VERSE_START.search(body)
    if not m:
        raise ValueError('no verse sign or double bar')
    return body[:m.start()].rstrip() + ' (::)'


def pitches(gabc):
    # Text markup may hold parentheses ("(Non repetitur.)"), which are not notes.
    for tag in ('v', 'alt', 'sp', 'i'):
        gabc = re.sub(rf'<{tag}>.*?</{tag}>', '', gabc, flags=re.S)
    out, do = [], None
    for group in re.findall(r'\(([^)]*)\)', gabc):
        group = group.split('|')[0]                      # drop NABC
        # Anything after the clef is notes: GregoBase has a few "(c3d)".
        clef = re.match(r'\s*([cf])b?([1-4])\s*', group)
        if clef:
            line = {'1': 3, '2': 5, '3': 7, '4': 9}[clef[2]]     # d f h j
            do = line - (3 if clef[1] == 'f' else 0)
            group = group[clef.end():]
        group = re.sub(r'\[[^\]]*\]|[{}]', '', group)
        group = re.sub(r'[a-mA-M][xy#]|[a-mA-M]\+|[zZ]0?', '', group)    # accidentals, custodes, breaks
        for note, repeat in re.findall(r"([a-mA-M])[<>~owqOQ.'_0-9]*([vs]{0,3})", group):
            if do is None:
                raise ValueError('note before any clef')
            out += [ord(note.lower()) - ord('a') - do] * max(len(repeat), 1)
    return tuple(out)


def similarity(a, b):
    """1 - Levenshtein distance / longer length."""
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return 1 - prev[-1] / max(len(a), len(b))


def classify(chants):
    """Single-linkage clusters within each mode; returns the table rows."""
    by_mode = defaultdict(list)
    for c in chants:
        by_mode[c['mode'] or '?'].append(c)
    rows = []
    for mode, group in sorted(by_mode.items()):
        parent = list(range(len(group)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i, j in itertools.combinations(range(len(group)), 2):
            if (group[i]['chant_group_id'] == group[j]['chant_group_id']
                    or similarity(group[i]['notes'], group[j]['notes']) >= THRESHOLD):
                parent[find(i)] = find(j)
        clusters = defaultdict(list)
        for i, c in enumerate(group):
            clusters[find(i)].append(c)
        for members in clusters.values():
            members.sort(key=book_order)
        ordered = sorted(clusters.values(),
                         key=lambda m: (-len({c['chant_group_id'] for c in m}), book_order(m[0])))
        for num, members in enumerate(ordered, 1):
            label = re.sub(r'\s*\((All\.|Alleluia)\)', '', members[0]['incipit']).strip()
            for c in members:
                rows.append({'chant_uuid': c['chant_uuid'], 'mode': mode, 'class_num': num,
                             'class_label': label, 'is_exact': int(c['notes'] == members[0]['notes']),
                             'alleluia_notes': ' '.join(map(str, c['notes'])),
                             'alleluia_gabc': c['gabc'], 'incipit': c['incipit'],
                             'chant_group_id': c['chant_group_id']})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--execute', action='store_true')
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding='utf-8')

    pw = keyring.get_password('liturgio-mysql', 'jcost')
    engine = create_engine(f'mysql+mysqlconnector://jcost:{pw}@localhost:3306/liturgio')

    with engine.connect() as conn:
        source = conn.execute(text(CHANTS_SQL)).mappings().all()
    chants = []
    for r in source:
        try:
            gabc = alleluia_part(elements_gabc_body(load_elements(r['elements'])))
            notes = pitches(gabc)
            if not notes:
                raise ValueError('no notes')
        except ValueError as exc:
            print(f"SKIPPED {r['chant_uuid']} {r['incipit']}: {exc}")
            continue
        chants.append({**r, 'gabc': gabc, 'notes': notes})

    rows = classify(chants)
    for (mode, num), members in itertools.groupby(rows, key=lambda r: (r['mode'], r['class_num'])):
        members = list(members)
        variants = sum(not r['is_exact'] for r in members)
        print(f"mode {mode} #{num} {members[0]['class_label']} ({len(members)}"
              f"{f', {variants} variant' if variants else ''}): "
              + '; '.join(r['incipit'] for r in members))
    print(f"\n{len(rows)} chants of {len(source)} in "
          f"{len({(r['mode'], r['class_num']) for r in rows})} classes")

    if not args.execute:
        print('Dry run; nothing written. Use --execute.')
        return
    with engine.begin() as conn:
        conn.execute(text(DDL))
    with engine.begin() as conn:
        conn.execute(text('DELETE FROM alleluia_classification'))
        conn.execute(text("""
            INSERT INTO alleluia_classification
                (chant_uuid, mode, class_num, class_label, is_exact, alleluia_notes, alleluia_gabc)
            VALUES (:chant_uuid, :mode, :class_num, :class_label, :is_exact, :alleluia_notes, :alleluia_gabc)
        """), rows)
    print('Written to alleluia_classification.')


if __name__ == '__main__':
    main()

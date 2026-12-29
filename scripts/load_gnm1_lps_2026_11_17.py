#!/usr/bin/env python3
"""
2026-11-17: lit_part_sources rows for the book GNM1 (Graduale Novi Mundi, Volume 1).

Every row is derived from a GRADUALE row: same slot (jurisdiction, epoch, part, wkday, cycles, rank,
option_num) and the same assignment_authority_code, with book='GNM1', the English option_txt, and
chant_uuid pointing at the English chant of the chant group (the Graduale chant when there is none).

1. Propers: the Sundays & Solemnities selection of GNM/VOLUME 1/build-gnm1-lps.sql (translated or not),
   plus Ash Wednesday. The Mass for the Dead, the Nuptial Mass and the Dedication anniversary get
   translated chants only.
2. Kyriale, per the TOC in publication_plan.md: copies of the GRADUALE rows for I, IV, VIII, IX (solemnities
   only), XI, XVII and XVIII. II ("other solemnities") is new: OT, rank SOLEMNITY, authority GNM.

Re-runnable: deletes the GNM1 rows it made (by their notes) first.

Usage:
    python scripts/load_gnm1_lps_2026_11_17.py [--execute]
"""
import argparse
import re
from collections import Counter

from sqlalchemy import text

from liturgio_tools.cli import get_rw_engine

PROPERS_SQL = """
select lps.*, coalesce(lps.chant_group_id, ch.chant_group_id) as group_id, false as translated_only
from lit_part_sources lps
left join chants ch on ch.chant_uuid = lps.chant_uuid
join lit_epoch le on le.slug = lps.lit_epoch_slug
join service_part sp on sp.part_id = lps.part_id
left join p_lit_rank plr on le.rank_code = plr.rank_code
where lps.book = 'GRADUALE'
  and sp.part_code in ('in', 'tr', 'of', 'co')
  and ((    (le.kind in ('season','subseason','week','mass') or lps.wkday = 1 or le.seq in (0,1) or plr.sort_order <= 60)
        and (lps.wkday is null or lps.wkday < 2 or plr.sort_order = 10))
       or le.slug = 'TQ-LENT-00-4')
union all
select lps.*, coalesce(lps.chant_group_id, ch.chant_group_id), true
from lit_part_sources lps
left join chants ch on ch.chant_uuid = lps.chant_uuid
join service_part sp on sp.part_id = lps.part_id
where lps.book = 'GRADUALE'
  and sp.service_code = 'MASS'
  and lps.lit_epoch_slug in ('liturgia-defunctorum', 'pro-sponsis', 'COM-DED-IPSA', 'COM-DED-ALIIS')
"""

ENGLISH_SQL = """
select chant_group_id, chant_uuid from chants
where origin_source = 'LOCAL' and version = 'english' and status <> 'rejected'
order by updated_at
"""

KYRIALE_SQL = """
select lps.*, sp.part_code from lit_part_sources lps join service_part sp on sp.part_id = lps.part_id
where lps.book = 'GRADUALE' and lps.option_txt like 'Kyriale %'
"""

# Groups with more than one English version, where the most recent one is not the right one.
ENGLISH_FOR = {
    ('PASC-AD_ASC-02', 589): 'local:8119346d-d99f-4c28-b008-48c989457c0d',         # Mitte manum... alleluia
    ('PASC-AD_ASC-04', 1549): 'local:5f72c960-dda6-4577-81b6-9b94dbc08526',        # Ego sum pastor bonus
    ('liturgia-defunctorum', 1549): 'local:67290c0a-f1f6-483a-8710-c1d3c53a6893',  # Ego sum pastor (sine Alleluia)
}

# Keyed by the Latin text lowercased, with spaces before ':' removed.
OPTION_TXT = {
    'ad libitum:': 'Ad libitum:',
    'vel ad libitum:': 'Or, ad libitum:',
    'ad libitum of.:': 'Ad libitum, Offertory:',
    'vel': 'Or:',
    'vel:': 'Or:',
    '—': 'Or:',
    'vel in.': 'Or, Introit:',
    'vel antiphona:': 'Or the antiphon:',
    'ut in dom. ii post nativitatem': 'As on the Second Sunday after Christmas',
    'vel ut in nativitate domini ad missam in die': 'Or as at the Mass during the Day on Christmas',
    'melodia altera:': 'Another melody:',
    'quando legitur evangelium de samaritana:': 'When the Gospel of the Samaritan woman is read:',
    'quando legitur evangelium de caeco nato:': 'When the Gospel of the man born blind is read:',
    'quando legitur evangelium de filio prodigo:': 'When the Gospel of the prodigal son is read:',
    'quando legitur evangelium de lazaro:': 'When the Gospel of Lazarus is read:',
    'quando legitur evangelium de muliere adultera:': 'When the Gospel of the woman caught in adultery is read:',
    'quando legitur evangelium ibant parentes iesu:': 'When the Gospel of the finding in the Temple is read:',
    'quando legitur aliud evangelium:': 'When another Gospel is read:',
    'tempore paschali:': 'In Eastertide:',
    'extra tempus quadragesimae:': 'Outside Lent:',
    **{numeral: numeral for numeral in ('I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X')},
}

# Kyriale: which GRADUALE rows each Missa keeps, and the book's English rubric for it.
KYRIALE_SCOPE = {
    1: 'Eastertide',
    4: 'Feasts of Apostles',
    8: 'For beginners',
    9: 'Solemnities of the Blessed Virgin Mary',
    11: 'Sundays in Ordinary Time',
    17: 'Sundays of Advent and Lent',
    18: 'Weekdays of Advent and Lent, and Masses for the Dead',
    2: 'Other solemnities',
}
KYRIALE_DETAIL = {
    '': '',
    ', Kyrie A': ', Kyrie A',
    ', Kyrie B': ', Kyrie B',
    ', Kyrie C': ', Kyrie C',
    ', Kyrie A: PRO DOMINICIS': ', Kyrie A, for Sundays',
    ', Kyrie B: PRO FESTIS ET MEMORIIS': ', Kyrie B, for feasts and memorials',
    ', Kyrie B: Ad Missam pro defunctis': ', Kyrie B, for Masses for the Dead',
    ': A Missa Vigiliae paschalis usque ad dominicam II Paschae inclusive et in dominica Pentecosten':
        ', from the Easter Vigil through the Second Sunday of Easter, and on Pentecost Sunday',
}

COLUMNS = ['jurisdiction', 'lit_epoch_slug', 'part_id', 'wkday', 'cycle_sun', 'cycle_wkday', 'wknum_mod_4',
           'wknum_mod_2', 'rank_code', 'option_num', 'option_txt', 'assignment_authority_code', 'book',
           'chant_uuid', 'chant_group_id', 'original_text', 'text_src', 'notes']


def english_option_txt(latin):
    if latin is None:
        return None
    key = re.sub(r'\s+:', ':', latin.strip())
    return OPTION_TXT.get(key) or OPTION_TXT[key.lower()]


def kyriale_option_txt(latin, number):
    roman, trope, detail = re.match(r'Kyriale (\w+)(?: \(([^)]*)\))?(.*?)(?: \[.*\])?$', latin).groups()
    scope = '' if 'for Masses for the Dead' in KYRIALE_DETAIL[detail] else f': {KYRIALE_SCOPE[number]}'  # already says when
    return f'Mass {roman}' + (f' ({trope})' if trope else '') + KYRIALE_DETAIL[detail] + scope


def derived(row, **changes):
    new = {column: row.get(column) for column in COLUMNS}
    new.update(book='GNM1', notes=f"From GRADUALE lit_part_sources {row['text_id']}")
    new.update(changes)
    return new


def proper_rows(conn):
    english = {}
    for group_id, chant_uuid in conn.execute(text(ENGLISH_SQL)):
        english[group_id] = chant_uuid  # ordered by updated_at, so the last one wins
    for row in conn.execute(text(PROPERS_SQL)).mappings():
        chant = ENGLISH_FOR.get((row['lit_epoch_slug'], row['group_id']), english.get(row['group_id']))
        if chant is None and row['translated_only']:
            continue
        yield derived(row,
                      option_txt=english_option_txt(row['option_txt']),
                      chant_uuid=chant or row['chant_uuid'],
                      chant_group_id=None if chant else row['chant_group_id'])


def kyriale_rows(conn):
    for row in conn.execute(text(KYRIALE_SQL)).mappings():
        number = row['option_num']
        if number not in KYRIALE_SCOPE:
            continue
        if number == 9 and row['rank_code'] not in ('SOLEMNITY', 'PROPER_SOLEMNITY'):
            continue
        if number == 2:  # GRADUALE: OT, any day.  GNM1: other solemnities only.
            yield derived(row, rank_code='SOLEMNITY', assignment_authority_code='GNM',
                          option_txt=kyriale_option_txt(row['option_txt'], number),
                          notes=f"GNM1 Kyriale selection: Missa II for other solemnities (chant from GRADUALE "
                                f"lit_part_sources {row['text_id']})")
            continue
        yield derived(row, option_txt=kyriale_option_txt(row['option_txt'], number))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()
    with get_rw_engine().connect() as conn:
        conn.execute(text(
            "INSERT IGNORE INTO p_sources (source_code, display_name, sort_order, is_active, notes) VALUES "
            "('GNM1', 'Graduale Novi Mundi, Volume 1', 16, 1, 'First edition of volume 1 of the Graduale Novi "
            "Mundi: Sundays, solemnities and the Kyriale. See Chant/GNM/VOLUME 1/publication_plan.md.')"))
        deleted = conn.execute(text(  # only this script's rows: others (e.g. 4988, OT-OT-23 co) were moved here by hand
            "DELETE FROM lit_part_sources WHERE book = 'GNM1' "
            "AND (notes LIKE 'From GRADUALE lit_part_sources %' OR notes LIKE 'GNM1 Kyriale selection%')")).rowcount
        rows = list(proper_rows(conn)) + list(kyriale_rows(conn))
        conn.execute(text(
            f"INSERT INTO lit_part_sources ({', '.join(COLUMNS)}) VALUES ({', '.join(':' + c for c in COLUMNS)})"),
            rows)
        print(f'deleted {deleted} old GNM1 rows, inserted {len(rows)}')
        print(Counter((r['assignment_authority_code'], 'kyriale' if (r['option_txt'] or '').startswith('Mass ')
                       else 'english' if r['chant_uuid'] and r['chant_uuid'].startswith('local:') else 'latin')
                      for r in rows))
        if a.execute:
            conn.commit()
        else:
            conn.rollback()
            print('dry run: rolled back (pass --execute to keep)')


if __name__ == '__main__':
    main()

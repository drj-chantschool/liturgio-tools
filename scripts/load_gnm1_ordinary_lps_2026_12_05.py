#!/usr/bin/env python3
"""
2026-12-05: lit_part_sources rows (book GNM1) for the parts of Graduale Novi Mundi, Volume 1 that are not
copied from GRADUALE propers or Kyriale rows (see load_gnm1_lps_2026_11_17.py for those):

1. Eucharistic Communions to be used ad libitum, the seven listed on GR 391: no epoch, the English chant.
2. The rest of the Ordinary, Latin from GregoBase:
   - Sprinkling rite: Asperges me (OT Sundays) and Vidi aquam (PASC Sundays), as the GRADUALE scopes them.
   - Mysterium fidei and Pater noster A/B/C: no epoch.
   - Gloria Patri tones I-VIII (sung with the Introit and Communion): no epoch. option_num = mode.
   - Paschal Alleluias I-VIII (added to the Introit, Offertory and Communion): PASC. option_num = mode.
   Neither is a part in itself, so both go on a new MASS part 'other' until service_part models them.

printed_page_num stays NULL (GNM1 has no `books` pages); the Graduale page is in ref_book/ref_page_num.

Re-runnable: deletes the GNM1 rows it made (by their notes) first.

Usage:
    python scripts/load_gnm1_ordinary_lps_2026_12_05.py [--execute]
"""
import argparse

from sqlalchemy import text

from liturgio_tools.cli import get_rw_engine

NOTES = 'GNM1 Ordinary and ad libitum Communions'
ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII']

IN, OF, CO, ASP, MYS, PAT = 1, 8, 9, 10, 15, 17

# (Latin chant, GR 1974 page), in the GR's order. The row points at the English chant of the group.
COMMUNIONS = [
    ('gregobase:3314', 228),  # Ego sum vitis vera
    ('gregobase:1203', 303),  # Gustate et videte
    ('gregobase:726', 170),   # Hoc corpus
    ('gregobase:677', 278),   # Manducaverunt
    ('gregobase:388', 319),   # Panem de caelo
    ('gregobase:782', 322),   # Panis quem ego dedero
    ('gregobase:798', 383),   # Qui manducat
]

GLORIA_PATRI = ['gregobase:4341', 'gregobase:4500', 'gregobase:4536', 'gregobase:4318',
                'gregobase:4332', 'gregobase:4319', 'gregobase:4652', 'gregobase:4624']  # GR 1961, 135*-137*

ALLELUIA = {
    IN: ['gregobase:18181', 'gregobase:19290', 'gregobase:19291', 'gregobase:19292',
         'gregobase:19293', 'gregobase:19294', 'gregobase:19295', 'gregobase:19296'],
    OF: ['gregobase:19305', 'gregobase:19247', 'gregobase:19307', 'gregobase:19308',
         'gregobase:19306', 'gregobase:19510', 'gregobase:19511', 'gregobase:19512'],
    CO: ['gregobase:19297', 'gregobase:19298', 'gregobase:19299', 'gregobase:19300',
         'gregobase:19301', 'gregobase:19302', 'gregobase:19303', 'gregobase:19304'],
}
ALLELUIA_AT = {IN: 'at the Introit', OF: 'at the Offertory', CO: 'at Communion'}

ENGLISH_SQL = """
select en.chant_uuid from chants la
join chants en on en.chant_group_id = la.chant_group_id
 and en.origin_source = 'LOCAL' and en.version = 'english' and en.status <> 'rejected'
where la.chant_uuid = :latin
order by en.updated_at desc limit 1
"""

COLUMNS = ['lit_epoch_slug', 'part_id', 'wkday', 'option_num', 'option_txt', 'chant_uuid', 'ref_book',
           'ref_page_num', 'assignment_authority_code', 'book', 'notes']


def row(epoch, part_id, option_num, option_txt, chant_uuid, page=None, wkday=None):
    return dict(lit_epoch_slug=epoch, part_id=part_id, wkday=wkday, option_num=option_num, option_txt=option_txt,
                chant_uuid=chant_uuid, ref_book='GRADUALE' if page else None, ref_page_num=page,
                assignment_authority_code='GRADUALE', book='GNM1', notes=NOTES)


def communion_rows(conn):
    for n, (latin, page) in enumerate(COMMUNIONS, 1):
        english = conn.execute(text(ENGLISH_SQL), {'latin': latin}).scalar_one()
        yield row(None, CO, n, 'Ad libitum', english, page)


def ordinary_rows(other):
    yield row('OT', ASP, 1, 'Sprinkling rite', 'gregobase:497', 707, wkday=1)
    yield row('PASC', ASP, 1, 'Sprinkling rite', 'gregobase:958', 708, wkday=1)
    yield row(None, MYS, 1, None, 'gregobase:7269', 810)
    for n, (chant, page) in enumerate([('gregobase:3326', 812), ('gregobase:16073', 813),
                                       ('gregobase:14470', 814)], 1):
        yield row(None, PAT, n, f"Tone {'ABC'[n - 1]}", chant, page)
    for mode, chant in enumerate(GLORIA_PATRI, 1):
        yield row(None, other, mode, f'Gloria Patri for the Introit and Communion, mode {ROMAN[mode - 1]}', chant)
    for part_id, chants in ALLELUIA.items():
        for mode, chant in enumerate(chants, 1):
            yield row('PASC', other, mode, f'Paschal Alleluia {ALLELUIA_AT[part_id]}, mode {ROMAN[mode - 1]}', chant)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args()
    with get_rw_engine().connect() as conn:
        conn.execute(text(
            "INSERT IGNORE INTO service_part (service_code, part_code, display_name, display_order, is_required, notes) "
            "VALUES ('MASS', 'other', 'Other', 990, 0, 'Chants sung with a part but not a part themselves (e.g. the "
            "Gloria Patri and Paschal Alleluia tones), until service_part models them.')"))
        other = conn.execute(text(
            "SELECT part_id FROM service_part WHERE service_code = 'MASS' AND part_code = 'other'")).scalar_one()
        deleted = conn.execute(text("DELETE FROM lit_part_sources WHERE book = 'GNM1' AND notes = :notes"),
                               {'notes': NOTES}).rowcount
        rows = list(communion_rows(conn)) + list(ordinary_rows(other))
        conn.execute(text(
            f"INSERT INTO lit_part_sources ({', '.join(COLUMNS)}) VALUES ({', '.join(':' + c for c in COLUMNS)})"),
            rows)
        print(f'deleted {deleted} old rows, inserted {len(rows)}')
        if a.execute:
            conn.commit()
        else:
            conn.rollback()
            print('dry run: rolled back (pass --execute to keep)')


if __name__ == '__main__':
    main()

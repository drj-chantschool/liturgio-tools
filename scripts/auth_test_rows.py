"""AUTH_TEST rows: throwaway copies for trying out row access by hand (liturgio-api /admin).

Copies four GregoBase chants to chants rows with origin_source AUTH_TEST, and the four Epiphany
Graduale assignments that use them to lit_part_sources rows with book and authority AUTH_TEST:

    part         copied chant   copied assignment points at
    in, gr       yes            the AUTH_TEST chant
    al, of       yes            the original GregoBase chant (so these two copies have no assignment)

AUTH_TEST is then an ordinary chant source and an ordinary book in the panel, administrators-only
until assigned. The copies have their own chant groups and "AUTH_TEST" incipits, and their own
assignment authority, so neither the matchers nor the real Epiphany rows are affected.

    python auth_test_rows.py            create (safe to repeat: replaces the earlier copies)
    python auth_test_rows.py --remove   delete them; codes, access settings and the CHECK stay
"""
import argparse

import keyring
from sqlalchemy import URL, create_engine, text

SRC = 'AUTH_TEST'
EPOCH = 'NAT-EPI-00-0'
PARTS = {'in': True, 'gr': True, 'al': False, 'of': False}  # part -> assignment uses the copied chant?
CHECK = ("(origin_source = 'GREGOBASE' AND origin_id IS NOT NULL AND chant_uuid = CONCAT('gregobase:', origin_id)) "
         "OR (origin_source = 'LOCAL' AND chant_uuid LIKE 'local:%' AND origin_id IS NULL) "
         "OR (origin_source = 'AUTH_TEST' AND origin_id IS NOT NULL AND chant_uuid = CONCAT('auth_test:', origin_id))")


def copy_row(c, table, where, params, changes, drop=()):
    """Insert a copy of one row, with some columns changed; generated columns are left out."""
    cols = c.execute(text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = :t AND generation_expression = ''"), {'t': table}).scalars().all()
    cols = [k for k in cols if k not in drop]
    sel = ', '.join(f':new_{k}' if k in changes else f'`{k}`' for k in cols)
    r = c.execute(text(f"INSERT INTO `{table}` ({', '.join(f'`{k}`' for k in cols)}) "
                       f"SELECT {sel} FROM `{table}` WHERE {where}"),
                  {**params, **{f'new_{k}': v for k, v in changes.items()}})
    assert r.rowcount == 1, (table, params, r.rowcount)
    return r.lastrowid


def remove(c):
    n = c.execute(text("DELETE FROM lit_part_sources WHERE book = :s AND assignment_authority_code = :s"),
                  {'s': SRC}).rowcount
    gids = c.execute(text("SELECT chant_group_id FROM chants WHERE origin_source = :s"), {'s': SRC}).scalars().all()
    m = c.execute(text("DELETE FROM chants WHERE origin_source = :s"), {'s': SRC}).rowcount
    for g in gids:
        c.execute(text("DELETE FROM chant_group WHERE chant_group_id = :g AND canonical_name LIKE 'AUTH_TEST%'"),
                  {'g': g})
    print(f'removed {n} assignments, {m} chants')


def create(c):
    c.execute(text("INSERT IGNORE INTO p_sources (source_code, display_name, sort_order, is_active, notes) "
                   "VALUES (:s, 'Access test (copied rows)', 99, 0, 'liturgio-tools/scripts/auth_test_rows.py')"),
              {'s': SRC})
    c.execute(text("INSERT IGNORE INTO p_assignment_authority (authority_code, display_name, sort_order, is_active, notes) "
                   "VALUES (:s, 'Access test', 99, 0, 'liturgio-tools/scripts/auth_test_rows.py')"), {'s': SRC})
    for part, use_copy in PARTS.items():
        o = c.execute(text(
            "SELECT l.text_id, l.chant_uuid, l.chant_group_id AS lps_group, ch.origin_id, ch.incipit, ch.chant_group_id "
            "FROM lit_part_sources l JOIN service_part p USING (part_id) JOIN chants ch USING (chant_uuid) "
            "WHERE l.lit_epoch_slug = :e AND l.book = 'GRADUALE' AND l.jurisdiction = 'UNIVERSAL' "
            "AND p.service_code = 'MASS' AND p.part_code = :p AND l.option_num = 1 "
            "AND ch.origin_source = 'GREGOBASE'"), {'e': EPOCH, 'p': part}).mappings().one()
        label = f"AUTH_TEST {o['incipit']}"
        gid = copy_row(c, 'chant_group', 'chant_group_id = :g', {'g': o['chant_group_id']},
                       {'canonical_name': label, 'incipit': label, 'text_key': None}, drop=('chant_group_id',))
        uuid = f"auth_test:{o['origin_id']}"
        copy_row(c, 'chants', 'chant_uuid = :u', {'u': o['chant_uuid']},
                 {'chant_uuid': uuid, 'origin_source': SRC, 'chant_group_id': gid, 'incipit': label,
                  'origin_hash': None, 'origin_pending_hash': None,
                  'notes': f"Access test copy of {o['chant_uuid']}"}, drop=('created_at', 'updated_at'))
        target = uuid if use_copy else o['chant_uuid']
        # No page: AUTH_TEST has no books rows.
        tid = copy_row(c, 'lit_part_sources', 'text_id = :t', {'t': o['text_id']},
                       {'book': SRC, 'assignment_authority_code': SRC, 'chant_uuid': target,
                        'chant_group_id': gid if use_copy and o['lps_group'] else o['lps_group'],
                        'printed_page_num': None, 'ref_page_num': None, 'ref_book': None, 'bbox': None,
                        'notes': f"Access test copy of text_id {o['text_id']}"},
                       drop=('text_id', 'created_at', 'updated_at'))
        print(f"{part}: chant {uuid} (group {gid}); assignment {tid} -> {target}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--remove', action='store_true')
    a = ap.parse_args()
    eng = create_engine(URL.create('mysql+mysqlconnector', 'jcost', keyring.get_password('liturgio-mysql', 'jcost'),
                                   'localhost', 3306, 'liturgio'))
    with eng.connect() as c:
        clause = c.execute(text("SELECT check_clause FROM information_schema.check_constraints WHERE "
                                "constraint_schema = DATABASE() AND constraint_name = 'chk_chants_origin'")).scalar()
        if not a.remove and SRC not in clause:
            c.execute(text("ALTER TABLE chants DROP CHECK chk_chants_origin, "
                           f"ADD CONSTRAINT chk_chants_origin CHECK ({CHECK})"))
            print('chk_chants_origin now allows AUTH_TEST')
    with eng.begin() as c:
        remove(c)
        if not a.remove:
            create(c)

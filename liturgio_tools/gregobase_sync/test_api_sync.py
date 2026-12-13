"""
Tests for gregobase_api_sync.py's record -> row mapping (no network, no database).
Run with: pytest test_api_sync.py -v
"""
import json
from datetime import datetime

from gregobase_api_sync import build_headers, diff_row, record_to_row

LABELS = {'tr': 'Tractus', 'hy': 'Hymnus'}


def rec(**kw):
    base = {
        'id': 889, 'incipit': 'Qui habitat', 'usage': 'tr', 'mode': '2', 'mode_var': None,
        'version': 'Solesmes', 'cantus_id': None, 'initial': 1, 'transcriber': 'Andrew Hinkley',
        'commentary': None, 'remarks': None, 'copyrighted': False, 'duplicate_of': None,
        'last_change': '2023-12-21T17:28:36Z', 'tags': [], 'gabc_verses': None, 'tex_verses': None,
        'sources': [{'id': 2, 'title': 'Graduale Romanum', 'year': 1961, 'page': '95'},
                    {'id': 3, 'title': 'The Liber Usualis', 'year': 1961, 'page': '533'}],
        'gabc': {'storage': 'string', 'elements': [{'type': 'gabc', 'content': '(f3) QUI(f_) (::)'}]},
    }
    base.update(kw)
    return base


def test_string_chant_is_plain_body_with_legacy_headers():
    row = record_to_row(rec(), LABELS)
    assert row['gabc'] == '(f3) QUI(f_) (::)'
    assert row['headers'] == ('name:Qui habitat;\noffice-part:Tractus;\nmode:2;\n'
                              'book:Graduale Romanum, 1961, p. 95 & The Liber Usualis, 1961, p. 533;\n'
                              'transcriber:Andrew Hinkley;')
    assert row['office-part'] == 'tr' and row['initial'] == 1 and row['copyrighted'] == 0
    assert row['last_change'] == datetime(2023, 12, 21, 17, 28, 36)


def test_transcriber_header_moves_to_headers():
    g = {'storage': 'string', 'elements': [{'type': 'gabc', 'content': 'name:X;\nannotation:Ant.;\n%%\n(c4) A(f) (::)'}]}
    row = record_to_row(rec(gabc=g, commentary='Ps. 90'), LABELS)
    assert row['gabc'] == '(c4) A(f) (::)'
    assert row['headers'].endswith('transcriber:Andrew Hinkley;\ncommentary:Ps. 90;\nname:X;\nannotation:Ant.;')


def test_list_chant_keeps_every_element_verbatim():
    els = [{'type': 'tex', 'content': '\\gresetclivisalignment{never}'},
           {'type': 'gabc', 'content': '(f3) QUI(f_) (::)'}]
    row = record_to_row(rec(gabc={'storage': 'list', 'elements': els}), LABELS)
    assert json.loads(row['gabc']) == [['tex', '\\gresetclivisalignment{never}'], ['gabc', '(f3) QUI(f_) (::)']]


def test_fields_the_old_scraper_could_not_see():
    row = record_to_row(rec(initial=0, tex_verses='2. Te corda\\\\', cantus_id='g00361',
                            mode_var=' ', duplicate_of=2267), LABELS)
    assert row['initial'] == 0
    assert row['tex_verses'] == '2. Te corda\\\\'
    assert row['cantusid'] == 'g00361'
    assert row['mode_var'] is None          # whitespace-only is empty
    assert row['duplicateof'] == 2267


def test_copyrighted_chant_keeps_our_gabc():
    new = record_to_row(rec(copyrighted=True, gabc=None), LABELS)
    old = {**new, 'copyrighted': 0, 'gabc': '(c4) A(f) (::)', 'gabc_verses': None, 'tex_verses': None}
    assert diff_row(new, old) == {'copyrighted': 1}


def test_unchanged_row_has_no_diff_and_new_row_writes_everything():
    new = record_to_row(rec(), LABELS)
    assert diff_row(new, dict(new)) == {}
    assert set(diff_row(new, None)) == set(new) - {'id'}


def test_headers_without_optional_fields():
    assert build_headers({'incipit': 'A', 'usage': None, 'mode': None, 'sources': [],
                          'transcriber': None, 'commentary': None}, LABELS) == 'name:A;'


def test_missing_incipit_stays_empty_so_chants_import_skips_the_stub():
    assert record_to_row(rec(incipit=''), LABELS)['incipit'] == ''

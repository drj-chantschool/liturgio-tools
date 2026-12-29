"""
Replace each \\element{...} in a .tex file with an engraved score, inside a new
timestamped snapshot directory that lualatex can build on its own:

    snapshot-2026-11-10-193000/
        root.tex       (with every \\input and \\include resolved inline)
        gabc/0001.gabc, 0002.gabc, ...
        *.cls          (copied from the folder the .tex file is in)
"""
import itertools
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from gabc_tools.elements import elements_gabc_body, elements_gabc_header, load_elements
from liturgio_tools.cli import get_ro_engine


def engrave(element, conn):
    """
    Stand-in for the chant engraver until it learns dict content: the GABC for one
    element. Dict content points at a `chants` row, which is always its latest version.
    """
    if isinstance(element[1], dict):
        elements = load_elements(conn.execute(
            text('SELECT elements FROM chants WHERE chant_uuid = :chant_uuid'),
            {'chant_uuid': element[1]['chant_uuid']},
        ).scalar_one())
    else:
        elements = [element]
    return elements_gabc_header(elements) + '\n%%\n' + elements_gabc_body(elements) + '\n'


def write_score(element, conn, snapshot, number):
    path = Path('gabc') / f'{number:04d}.gabc'
    (snapshot / path).write_text(engrave(element, conn), encoding='utf-8')
    return '\\gregorioscore{' + path.as_posix() + '}'


def replace_elements(source, replace):
    """
    Replace each \\element{<json>} in source with replace(element). The JSON value is
    decoded in place, so text after the closing brace (e.g. \\label{...}) is untouched.
    """
    decoder = json.JSONDecoder()
    out = []
    pos = 0
    for match in re.finditer(r'\\element\{', source):
        if match.start() < pos:
            continue
        element, end = decoder.raw_decode(source, match.end())
        if source[end:end + 1] != '}':
            raise ValueError(f'Expected "}}" after \\element JSON at offset {end}')
        out.append(source[pos:match.start()])
        out.append(replace(element))
        pos = end + 1
    out.append(source[pos:])
    return ''.join(out)


INCLUDE = re.compile(r'\\(input|include)\{([^}]*)\}')
# Lines that let an included file compile on its own, dropped when it is inlined.
STANDALONE = re.compile(
    r'^[ \t]*\\(?:documentclass(?:\[[^\]]*\])?\{[^}]*\}|begin\{document\}|end\{document\}).*\n?',
    re.MULTILINE,
)


def resolve_includes(path, seen=()):
    """
    The text of the .tex file at path with each \\input{...} and \\include{...} replaced
    by the text of the file it names, recursively, so the snapshot doesn't depend on
    files outside it. Names resolve against the including file's folder, adding .tex
    when there is no such file without it; commented-out lines are left alone. An
    included file's \\documentclass, \\begin{document} and \\end{document} lines are
    dropped, so it can still be compiled on its own.
    """
    path = path.resolve()
    if path in seen:
        raise ValueError(f'{path} includes itself')
    source = path.read_text(encoding='utf-8')

    def replace(match):
        line = source[source.rfind('\n', 0, match.start()) + 1:match.start()]
        if re.search(r'(?<!\\)%', line):
            return match.group(0)
        name = path.parent / match.group(2).strip()
        if not name.is_file():
            name = name.with_name(name.name + '.tex')
        body = STANDALONE.sub('', resolve_includes(name, (*seen, path)))
        if match.group(1) == 'include':
            return '\\clearpage\n' + body + '\n\\clearpage'
        return body

    return INCLUDE.sub(replace, source)


def precompile(tex):
    source = Path(tex)
    snapshot = source.parent / datetime.now().strftime('snapshot-%Y-%m-%d-%H%M%S')
    (snapshot / 'gabc').mkdir(parents=True)
    for cls in source.parent.glob('*.cls'):
        shutil.copy(cls, snapshot)

    numbers = itertools.count(1)
    with get_ro_engine().connect() as conn:
        (snapshot / 'root.tex').write_text(replace_elements(
            resolve_includes(source),
            lambda element: write_score(element, conn, snapshot, next(numbers)),
        ), encoding='utf-8')
    print(snapshot)

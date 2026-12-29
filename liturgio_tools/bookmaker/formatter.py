"""
Turn TOC.json into a .tex file. Chants stay as \\element{...} macros for the
precompiler.

format_spec.json has a preamble, a postamble, and one section command per depth.
The preamble and postamble may each be a string or a list of strings, which are
joined with no separator (so each list item ends with its own "\n").
"$name" in a command is replaced by the node's name. A node whose name is null
prints no command, but its children still go one level deeper.

Its "element" template prints each content node: "$content" is the content, and
each of the node's fields (see the builder) is "$<field>". Keep the
\\element{$content} macro on a line of its own: the precompiler replaces up to the
last "}" on that line.
"""
import json
from pathlib import Path
from string import Template


def latex_escape(name):
    return str(name).translate({ord(char): '\\' + char for char in '&%#_$'})


def joined(text):
    return text if isinstance(text, str) else ''.join(text)


def format_nodes(nodes, spec, depth=0):
    lines = []
    for node in nodes:
        if node['name'] is not None:
            lines.append(Template(spec['section_commands'][depth]).substitute(name=latex_escape(node['name'])))
        if node['content'] is not None:
            fields = {field: latex_escape(value) for field, value in node['fields'].items()}
            lines.append(Template(spec['element']).substitute(content=node['content'], **fields))
        lines += format_nodes(node['children'], spec, depth + 1)
    return lines


def write_tex(toc, spec, tex):
    toc = json.loads(Path(toc).read_text(encoding='utf-8'))
    spec = json.loads(Path(spec).read_text(encoding='utf-8'))
    lines = [joined(spec['preamble'])] + format_nodes(toc, spec) + [joined(spec['postamble'])]
    Path(tex).write_text('\n'.join(lines) + '\n', encoding='utf-8')

"""
Run a query and turn its rows into TOC.json.

schema.json names the heading columns, outermost first, the content column, and
any other columns ("fields") to carry onto each content node for the formatter:

    {"headings": ["section", "subsection", "part"], "content": "element", "fields": ["part"]}

The query's ORDER BY decides the order: each heading keeps the place where it
first appears. A NULL heading becomes a node with "name": null.
"""
import json
from pathlib import Path

from sqlalchemy import text

from liturgio_tools.cli import get_ro_engine


def child_named(node, name):
    for child in node['children']:
        if child['name'] == name:
            return child
    node['children'].append({'name': name, 'content': None, 'children': []})
    return node['children'][-1]


def build_toc(rows, schema):
    root = {'children': []}
    for row in rows:
        node = root
        for column in schema['headings']:
            node = child_named(node, row[column])
        node['content'] = row[schema['content']]
        node['fields'] = {column: row[column] for column in schema.get('fields', [])}
    return root['children']


def build(query, schema, toc):
    schema = json.loads(Path(schema).read_text(encoding='utf-8'))
    with get_ro_engine().connect() as conn:
        rows = conn.execute(text(Path(query).read_text(encoding='utf-8'))).mappings().all()
    Path(toc).write_text(json.dumps(build_toc(rows, schema), indent=2, ensure_ascii=False), encoding='utf-8')

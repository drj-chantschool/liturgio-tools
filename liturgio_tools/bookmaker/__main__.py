"""
Make a book in stages. Each stage reads the previous stage's file, so any of
them can be hand-edited before the next stage runs.
"""
import argparse

from liturgio_tools.bookmaker import builder, formatter, precompiler

EPILOG = """\
flow:
  query.sql + schema.json  -> [builder]     -> TOC.json
  TOC.json + format_spec   -> [formatter]   -> book.tex (chants as \\element{...})
  book.tex                 -> [precompiler] -> snapshot-<timestamp>/root.tex + gabc/
  root.tex                 -> [lualatex]    -> PDF

run 'python -m liturgio_tools.bookmaker <stage> -h' for a stage's details.
"""

parser = argparse.ArgumentParser(
    prog='python -m liturgio_tools.bookmaker',
    description=__doc__,
    epilog=EPILOG,
    formatter_class=argparse.RawDescriptionHelpFormatter,
)
stages = parser.add_subparsers(title='stage', metavar='stage', required=True)


def add_stage(name, module, help, run, *arguments):
    stage = stages.add_parser(name, help=help, description=module.__doc__,
                              formatter_class=argparse.RawDescriptionHelpFormatter)
    for argument, argument_help in arguments:
        stage.add_argument(argument, help=argument_help)
    stage.set_defaults(run=run)


add_stage('builder', builder, 'the first stage: run a query and write TOC.json',
          lambda args: builder.build(args.query, args.schema, args.toc),
          ('query', 'the .sql file'), ('schema', 'schema.json: heading columns and content column'),
          ('toc', 'TOC.json to write'))
add_stage('formatter', formatter, 'the second stage: turn TOC.json into a .tex file with \\element macros',
          lambda args: formatter.write_tex(args.toc, args.spec, args.tex),
          ('toc', 'TOC.json from the builder'), ('spec', 'format_spec.json: preamble, section commands, postamble'),
          ('tex', '.tex file to write'))
add_stage('precompiler', precompiler, 'the third stage: engrave the chants into a snapshot lualatex can build',
          lambda args: precompiler.precompile(args.tex),
          ('tex', '.tex file from the formatter'))

args = parser.parse_args()
args.run(args)

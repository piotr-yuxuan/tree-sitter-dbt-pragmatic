#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Parse every file of a corpus with a parser and print what each tree holds.

Usage: bench/run PARSER [TSV [DIR]]

PARSER is a parser's folder (standard, snowflake, or a path to a variant);
TSV a corpus list, bench/corpus.tsv by default; DIR the corpus's clones,
$DBT_PRAGMATIC_CORPUS by default. One row per file on stdout, tab-separated:

    project path kind clean loose rest structured partly opaque hash

kind is model or macro; clean 1 when no ERROR or MISSING node; loose the
bytes of stray loose text (not a command's or a set operation's); rest the
bytes of opaque Jinja in `{{ }}` (a head's rest is not counted: it was part
of a tag wholly opaque before heads were parsed); then the `{{ }}` of a
clean file, structured, partly
structured, opaque; and a hash of the tree's named nodes and ranges. Totals
go to stderr, a line per kind, macros (files under a `macros/` folder) and
other files: the clean files, all the files, and the clean ones' share.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import projects
import trees

# At most four workers, as the repository's rules say.
WORKERS = 4
# How the totals name each kind: a file not under `macros/` is not
# always a model, as tests and analyses are not.
LABELS = {"macro": "macros", "model": "other files"}
_parser = None


def start(parser: str) -> None:
    """Load PARSER in a worker."""
    global _parser  # noqa: PLW0603 one parser per worker process, loaded once
    import tree_sitter  # noqa: PLC0415 loaded in the worker, after the fork
    _parser = tree_sitter.Parser(trees.language(parser))


def row(item: tuple[Path, str, str]) -> str:
    """Return the row of the file PATH of PROJECT, under the corpus CORPUS."""
    corpus, project, path = item
    tree = _parser.parse((corpus / path).read_bytes())
    measure = trees.measure(tree)
    return "\t".join([project, path, projects.kind(path), *map(str, measure)])


def main() -> int:
    """Print every row and the totals; return the exit status."""
    arguments, tsv, corpus = projects.command_line(__doc__, 1)
    parser = arguments[0]
    trees.language(parser)  # built once, before the workers load it
    found = projects.files(corpus, tsv)
    items = [(corpus, project, path) for project, path in found]
    totals = {"model": [0, 0], "macro": [0, 0]}
    with ProcessPoolExecutor(WORKERS, initializer=start, initargs=(parser,)) as pool:
        for line in pool.map(row, items, chunksize=16):
            sys.stdout.write(line + "\n")
            cells = line.split("\t")
            totals[cells[2]][0] += 1
            totals[cells[2]][1] += int(cells[3])
    for kind, (files, clean) in totals.items():
        share = f"{100 * clean / files:.1f}%" if files else "no file"
        sys.stderr.write(f"{LABELS[kind]}: {clean} of {files} clean, {share}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

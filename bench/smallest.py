#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Show, for each file listed on stdin, the smallest error of its tree.

Usage: bench/smallest PARSER < LIST

LIST holds one path per line, absolute or relative to $DBT_PRAGMATIC_CORPUS,
as bench/run prints them. For each file with an ERROR or MISSING node, the
smallest one, `=== path:line:column KIND`, and the lines around it.
"""

import os
import sys
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trees

CONTEXT = 2
WIDTH = 140


def main() -> int:
    """Print each file's smallest error; return the exit status."""
    if len(sys.argv) != 2:  # noqa: PLR2004 PARSER
        sys.exit(__doc__)
    parser = tree_sitter.Parser(trees.language(sys.argv[1]))
    corpus = Path(os.environ.get("DBT_PRAGMATIC_CORPUS", "."))
    for line in sys.stdin:
        path = line.rstrip("\n")
        if not path:
            continue
        text = (corpus / path).read_bytes()
        tree = parser.parse(text)
        errors = [n for n in trees.nodes(tree) if n.is_error or n.is_missing]
        if not errors:
            continue
        node = min(errors, key=lambda n: n.end_byte - n.start_byte)
        row, column = node.start_point
        kind = "MISSING " + node.type if node.is_missing else "ERROR"
        sys.stdout.write(f"=== {path}:{row + 1}:{column} {kind}\n")
        lines = text.decode(errors="replace").splitlines()
        for shown in lines[max(row - CONTEXT, 0):row + CONTEXT]:
            sys.stdout.write(shown[:WIDTH] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

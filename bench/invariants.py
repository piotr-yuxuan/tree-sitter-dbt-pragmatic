#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Count the named nodes that start or end on white space, over a corpus.

Usage: bench/invariants PARSER [TSV [DIR]]   (as bench/run)

Prints `violations N` on stdout; per node type, its count and a first
example, `path:line:column`, on stderr. Left out: the root, which spans
the whole file; nodes of no width (MISSING); ERROR nodes and the nodes that
hold one, whose extent is error recovery's, not the grammar's (an unclosed
string runs to the end of the file).
"""

import sys
from collections import Counter
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import projects
import trees

WHITE = b" \t\n\r\f\v"


def main() -> int:
    """Print the count; return the exit status."""
    arguments, tsv, corpus = projects.command_line(__doc__, 1)
    parser = tree_sitter.Parser(trees.language(arguments[0]))
    counts: Counter[str] = Counter()
    examples: dict[str, str] = {}
    for _, path in projects.files(corpus, tsv):
        text = (corpus / path).read_bytes()
        for node in trees.nodes(parser.parse(text)):
            start, end = node.start_byte, node.end_byte
            if not node.is_named or node.has_error or start == end or not node.parent:
                continue
            if text[start] in WHITE or text[end - 1] in WHITE:
                counts[node.type] += 1
                row, column = node.start_point
                examples.setdefault(node.type, f"{path}:{row + 1}:{column}")
    for kind, count in counts.most_common():
        sys.stderr.write(f"{count}\t{kind}\t{examples[kind]}\n")
    sys.stdout.write(f"violations {sum(counts.values())}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

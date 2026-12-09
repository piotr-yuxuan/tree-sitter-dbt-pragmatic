#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Measure how far an error spreads after an edit, against ref-5.

Usage: bench/edits PARSER [TSV [DIR]]   (as bench/run)

For each file that PARSER reads clean, and ref-5 too once it exists, two
edits seeded by the file's path: one line deleted, and the file cut at one
byte. Each edited text is parsed alone; its bytes under ERROR nodes,
outermost only, are summed. Prints on stdout `error_bytes N`, then, once
bench/ref-5 exists, `reference_error_bytes N` of ref-5's PARSER on the
same texts, and `files N`.
"""

import hashlib
import random
import sys
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import builds
import projects
import trees


def edits(path: str, text: bytes) -> list[bytes]:
    """Return TEXT with one line deleted, and TEXT cut, both seeded by PATH."""
    seed = random.Random(hashlib.sha256(path.encode()).digest())  # noqa: S311 not secret
    lines = text.splitlines(keepends=True)
    gone = seed.randrange(len(lines))
    cut = seed.randrange(len(text))
    return [b"".join(lines[:gone] + lines[gone + 1:]), text[:cut]]


def error_bytes(tree: tree_sitter.Tree) -> int:
    """Return the bytes under TREE's ERROR nodes, outermost only."""
    total, end = 0, -1
    for node in trees.nodes(tree):
        if node.is_error and node.start_byte >= end:
            total += node.end_byte - node.start_byte
            end = node.end_byte
    return total


def main() -> int:
    """Print the sums; return the exit status."""
    arguments, tsv, corpus = projects.command_line(__doc__, 1)
    parsers = [tree_sitter.Parser(trees.language(arguments[0]))]
    reference = builds.reference(arguments[0])
    if reference is not None:
        parsers.append(tree_sitter.Parser(trees.language(str(reference))))
    sums = [0] * len(parsers)
    files = 0
    for _, path in projects.files(corpus, tsv):
        text = (corpus / path).read_bytes()
        if not text or any(p.parse(text).root_node.has_error for p in parsers):
            continue
        files += 1
        for edited in edits(path, text):
            for i, parser in enumerate(parsers):
                sums[i] += error_bytes(parser.parse(edited))
    sys.stdout.write(f"error_bytes {sums[0]}\n")
    if reference is not None:
        sys.stdout.write(f"reference_error_bytes {sums[1]}\n")
    sys.stdout.write(f"files {files}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

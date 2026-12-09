#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Compare the `{{ }}` of two parsers, over the files both read clean.

Usage: bench/diff ref-5 PARSER [TSV [DIR]]   (TSV and DIR as bench/run)

ref-5 is PARSER as bench/ref-5's commit built it. For each file clean in
both, the subtrees of the `{{ }}` (`jinja_expression`) that both parsers
read are compared, node kinds and ranges; a `{{ }}` that only one of them
reads (in a comment, which ref-5 did not parse) is counted apart. Prints
on stdout `changed N` (files with a `{{ }}` read differently), `only_new N`
and `only_reference N` (`{{ }}` read by one parser alone), then up to five
changed files with their first difference.
"""

import sys
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import builds
import projects
import trees

SHOW = 5


def expressions(tree: tree_sitter.Tree) -> dict[int, list[tuple[str, int, int]]]:
    """Return each outermost `{{ }}` of TREE by its start: kinds and ranges."""
    found: dict[int, list[tuple[str, int, int]]] = {}
    end = -1
    for node in trees.nodes(tree):
        if node.type == "jinja_expression" and node.start_byte >= end:
            end = node.end_byte
            found[node.start_byte] = [(n.type, n.start_byte, n.end_byte)
                                      for n in trees.nodes(node) if n.is_named]
    return found


def compare(before: dict, after: dict, counts: dict[str, int]) -> int | None:
    """Count how BEFORE's `{{ }}` and AFTER's differ; return the first changed."""
    counts["only_new"] += len(after.keys() - before.keys())
    counts["only_reference"] += len(before.keys() - after.keys())
    both = before.keys() & after.keys()
    differ = [start for start in both if before[start] != after[start]]
    counts["changed"] += bool(differ)
    return min(differ) if differ else None


def main() -> int:
    """Print the comparison; return the exit status."""
    arguments, tsv, corpus = projects.command_line(__doc__, 2)
    if arguments[0] != "ref-5":
        sys.exit(__doc__)
    reference = builds.reference(arguments[1])
    if reference is None:
        sys.exit("bench/ref-5 is missing")
    old = tree_sitter.Parser(trees.language(str(reference)))
    new = tree_sitter.Parser(trees.language(arguments[1]))
    counts = {"changed": 0, "only_new": 0, "only_reference": 0}
    shown = []
    for _, path in projects.files(corpus, tsv):
        text = (corpus / path).read_bytes()
        a, b = old.parse(text), new.parse(text)
        if a.root_node.has_error or b.root_node.has_error:
            continue
        first = compare(expressions(a), expressions(b), counts)
        if first is not None:
            shown.append(f"{path}:{text.count(b'\n', 0, first) + 1}")
    for key, value in counts.items():
        sys.stdout.write(f"{key} {value}\n")
    for item in shown[:SHOW]:
        sys.stdout.write(f"  {item}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

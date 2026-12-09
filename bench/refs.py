#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Compare the references that queries/jinja/refs.scm finds with a grep's.

Usage: bench/refs PARSER [TSV [DIR]]   (as bench/run)

The grep is spike 4's: every `ref(…)` or `source(…)` on one line, a word
boundary before. One it finds is missed when no `dbt_ref` or `dbt_source`
node of the query's captures starts on its name, or has its `ref` or
`source` there, as `pkg.ref(…)` does. Prints on stdout:

    missed N
    missed_in_comments N   in the `{{ }}` of a `--` or `/* */` comment
    missed_in_heads N      in the head of a tag the whitelist parses

and on stderr the first misses of each class, `path:line: text`.
"""

import re
import sys
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import projects
import trees

GREP = re.compile(rb"\b(ref|source)\([^)\n]*\)")
# Decision 11's whitelist: `set a[, b] = V`, `if V`, `for a[, b] in V`,
# `do V`, V starting with a dbt value and holding no `{` outside a string.
NAME = r"[A-Za-z_]\w*"
HEAD = re.compile(
    rf"\{{%[-+]?\s*(?:set\s+{NAME}(?:\s*,\s*{NAME})?\s*=|if\b|"
    rf"for\s+{NAME}(?:\s*,\s*{NAME})?\s+in\b|do\b)\s*"
    r"(?P<value>[A-Za-z_0-9'\"\[](?:[^{'\"%]|'[^']*'|\"[^\"]*\"|%(?!\}))*)[-+]?%\}",
    re.DOTALL,
)
TAG = re.compile(rb"\{%.*?%\}", re.DOTALL)
EXPRESSION = re.compile(rb"\{\{.*?\}\}", re.DOTALL)
WHITE = b" \t\n\r\f\v"
SHOW = 5


def classes(text: bytes, tree: tree_sitter.Tree) -> list[tuple[int, int, int]]:
    """Return the spans where a miss has a class, as (start, end, class).

    Class 1: a `{{ }}` inside one of TREE's comments; class 2: the head of
    a tag of TEXT that the whitelist parses, outside a skipped branch, which
    is never parsed.
    """
    nodes = list(trees.nodes(tree))
    skipped = [(n.start_byte, n.end_byte) for n in nodes if n.type == "skipped_branch"]
    spans = [(m.start(), m.end(), 1) for n in nodes if n.type == "comment"
             for m in EXPRESSION.finditer(text, n.start_byte, n.end_byte)]
    for tag in TAG.finditer(text):
        head = HEAD.fullmatch(tag.group().decode(errors="replace"))
        if head and not any(start <= tag.start() < end for start, end in skipped):
            spans.append((tag.start(), tag.end(), 2))
    return spans


def starts(query: tree_sitter.Query, tree: tree_sitter.Tree, text: bytes) -> set[int]:
    """Return where the captures of QUERY in TREE start, white space skipped.

    A node that starts on white space still names the reference after it.
    A qualified one, `pkg.ref(…)`, starts on its object: where its `ref` or
    `source` starts counts too, as the grep finds it there.
    """
    found = set()
    for nodes in tree_sitter.QueryCursor(query).captures(tree.root_node).values():
        for node in nodes:
            start = node.start_byte
            while start < node.end_byte and text[start] in WHITE:
                start += 1
            found.add(start)
            found.update(child.start_byte for child in node.children
                         if child.type in ("ref", "source"))
    return found


def main() -> int:
    """Print the misses; return the exit status."""
    arguments, tsv, corpus = projects.command_line(__doc__, 1)
    language = trees.language(arguments[0])
    parser = tree_sitter.Parser(language)
    source = (trees.ROOT / "queries" / "jinja" / "refs.scm").read_text()
    query = tree_sitter.Query(language, source)
    missed = {0: [], 1: [], 2: []}  # elsewhere, in a comment, in a head
    for _, path in projects.files(corpus, tsv):
        text = (corpus / path).read_bytes()
        tree = parser.parse(text)
        found = starts(query, tree, text)
        spans = None
        for match in GREP.finditer(text):
            if match.start() in found:
                continue
            spans = spans if spans is not None else classes(text, tree)
            kind = next((k for s, e, k in spans if s <= match.start() < e), 0)
            line = text.count(b"\n", 0, match.start()) + 1
            name = match.group().decode(errors="replace")
            missed[kind].append(f"{path}:{line}: {name}")
    for kind, label in ((1, "in a comment"), (2, "in a head"), (0, "elsewhere")):
        for miss in missed[kind][:SHOW]:
            sys.stderr.write(f"{label}: {miss}\n")
    sys.stdout.write(f"missed {sum(map(len, missed.values()))}\n")
    sys.stdout.write(f"missed_in_comments {len(missed[1])}\n")
    sys.stdout.write(f"missed_in_heads {len(missed[2])}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

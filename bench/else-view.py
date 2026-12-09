#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Measure the else view on a corpus: `else` lines recovered, agreement.

Usage: bench/else-view [PARSER [TSV [DIR]]]

PARSER is a parser's folder, standard by default; TSV a corpus list,
bench/corpus.tsv by default; DIR the corpus's clones, $DBT_PRAGMATIC_CORPUS
by default. Prints on stdout, as docs/else-view.md defines them:

    models P
    macros P
    agree yes|no

P is the percentage of `else` lines that the parse of the blanked view
recovers; agree is yes when every file inside the check agrees with the
first parse. On stderr: the lines counted, and the files outside the check
or disagreeing.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "else-view"))
import else_view
import projects
import trees

# At most four workers, as the repository's rules say.
WORKERS = 4
# What a node of the first parse is: a skipped region, or one tag.
NODE_KINDS = {"skipped_branch": "region"} | dict.fromkeys(
    ["jinja_tag", "jinja_block_tag", "jinja_set_tag", "jinja_if_tag",
     "jinja_for_tag", "jinja_do_tag"], "tag")
# The heads of a loop's separator block, which the scanner skips whole.
SEPARATORS = {b"not loop.last", b"not loop.first"}
# What a file's region is: where the scanner's skipping starts, and its block.
Region = tuple[int, else_view.Block]
_parser: tree_sitter.Parser | None = None


class Row(NamedTuple):
    """What a file gives: its `else` lines, those recovered, its agreement.

    AGREES is true outside the check; NOTE, empty unless the file is outside
    the check or disagrees, says which and what differs.
    """

    path: str
    kind: str
    lines: int
    recovered: int
    outside: bool
    agrees: bool
    note: str


def start(parser: str) -> None:
    """Load PARSER in a worker."""
    global _parser  # noqa: PLW0603 one parser per worker process, loaded once
    _parser = tree_sitter.Parser(trees.language(parser))


def regions(found: list[else_view.Block]) -> list[Region]:
    """Return the regions the scanner skips in the blocks FOUND, outermost only.

    A region runs from a block's first `elif` or `else` tag, or from a
    separator block's opening tag, to the block's end.
    """
    candidates: list[Region] = []
    for block in found:
        head = b" ".join(block.opening.rest.split()).rstrip(b" -+")
        separator = block.opening.word == b"if" and head in SEPARATORS
        if separator or block.branches:
            first = block.opening.start if separator else block.branches[0].start
            candidates.append((first, block))
    out: list[Region] = []
    for first, block in sorted(candidates):
        if not out or first >= out[-1][1].end:
            out.append((first, block))
    return out


def else_lines(data: bytes, skipped: list[Region],
               found: list[else_view.Tag]) -> set[int]:
    """Return the lines, from 0, of DATA in an `else` branch of the regions SKIPPED.

    A branch runs from its tag's line to the next tag's line; a line shared
    by two branches is the first's. FOUND gives where each end tag starts.
    """
    end_tag = {tag.end: tag.start for tag in found}
    labels: dict[int, bytes] = {}
    for _, block in skipped:
        starts = [tag.start for tag in block.branches]
        starts.append(end_tag.get(block.end, block.end))
        for tag, (first, last) in zip(block.branches, pairwise(starts), strict=True):
            lines = range(data.count(b"\n", 0, first), data.count(b"\n", 0, last) + 1)
            for line in lines:
                labels.setdefault(line, tag.word)
    return {line for line, word in labels.items() if word == b"else"}


def bad_lines(tree: tree_sitter.Tree) -> set[int]:
    """Return the lines an ERROR, MISSING or stray loose node of TREE covers.

    Stray as bench/run counts it: an outermost loose node not a command's or
    a set operation's.
    """
    lines: set[int] = set()
    loose_end = -1
    for node in trees.nodes(tree):
        outermost = node.type == "loose" and node.start_byte >= loose_end
        stray = outermost and node.parent.type not in trees.KEEPS_LOOSE
        loose_end = node.end_byte if outermost else loose_end
        if node.is_error or node.is_missing or stray:
            lines.update(range(node.start_point.row, node.end_point.row + 1))
    return lines


def disagreement(found: list[else_view.Tag], skipped: list[Region],
                 tree: tree_sitter.Tree, data: bytes) -> str:
    """Return how the regions and tags differ from TREE's nodes; empty if not."""
    region_ranges = [(first, block.end) for first, block in skipped]
    view = dict.fromkeys(region_ranges, "region")
    for tag in found:
        if not any(a <= tag.start < b for a, b in region_ranges):
            view[tag.start, tag.end] = "tag"
    parse = {}
    for node in trees.nodes(tree):
        kind = NODE_KINDS.get(node.type)
        if kind:
            parse[node.start_byte, node.end_byte] = kind
        elif node.type == "jinja_raw" and not node.is_missing:  # its two tags
            text = data[node.start_byte:node.end_byte]
            parse[node.start_byte, node.start_byte + text.index(b"%}") + 2] = "tag"
            parse[node.start_byte + text.rindex(b"{%"), node.end_byte] = "tag"
    if view == parse:
        return ""
    view_only = sorted(view.items() - parse.items())[:3]
    parse_only = sorted(parse.items() - view.items())[:3]
    return f"view only {view_only}, parse only {parse_only}"


def measure(item: tuple[Path, str]) -> Row:
    """Return the row of the file PATH, under the corpus CORPUS."""
    corpus, path = item
    data = (corpus / path).read_bytes()
    found = else_view.tags(data)
    found_blocks = else_view.blocks(found, len(data))
    skipped = regions(found_blocks)
    tree = _parser.parse(data)
    outside = tree.root_node.has_error
    detail = disagreement(found, skipped, tree, data)
    note = f"disagrees: {detail}" if detail else ""
    if outside:
        note = f"outside the check, {note or 'agrees'}"
    wanted = else_lines(data, skipped, found)
    recovered = 0
    if wanted:
        view = else_view.blank(data, else_view.cuts(found_blocks))
        recovered = len(wanted - bad_lines(_parser.parse(view)))
    agrees = outside or not detail
    kind = projects.kind(path)
    return Row(path, kind, len(wanted), recovered, outside, agrees, note)


def main() -> int:
    """Print the figures; return 0."""
    arguments, tsv, corpus = projects.command_line(__doc__, min(len(sys.argv) - 1, 1))
    parser = (arguments or ["standard"])[0]
    trees.language(parser)  # built once, before the workers load it
    items = [(corpus, path) for _, path in projects.files(corpus, tsv)]
    totals = {"model": [0, 0], "macro": [0, 0]}
    agree = True
    checked = 0
    with ProcessPoolExecutor(WORKERS, initializer=start, initargs=(parser,)) as pool:
        for row in pool.map(measure, items, chunksize=16):
            totals[row.kind][0] += row.lines
            totals[row.kind][1] += row.recovered
            agree &= row.agrees
            checked += not row.outside
            if row.note:
                sys.stderr.write(f"{row.path}: {row.note}\n")
    for kind, (lines, recovered) in totals.items():
        sys.stdout.write(f"{kind}s {100 * recovered / max(lines, 1):.1f}\n")
        sys.stderr.write(f"{kind}s: {recovered} of {lines} else lines recovered\n")
    sys.stderr.write(f"files checked: {checked} of {len(items)}\n")
    sys.stdout.write(f"agree {'yes' if agree else 'no'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

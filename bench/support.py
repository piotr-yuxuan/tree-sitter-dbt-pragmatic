#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Count what each grammar reads of five units on the pinned projects.

Usage: bench/support CORPUS HELDOUT SQL [--check FILE...]

CORPUS and HELDOUT are the sets' clones; SQL the clone of the external
grammar that bench/grammars.tsv pins. Prints Markdown: per set and family a
heading and a table whose rows are files, lines, macros, CTEs and queries,
and whose cells are the units read and their share, for tree-sitter-sql,
the family's plain parser, and its Jinja parser as the files are and after
`fix` and `fix --set-blocks`. Each file that Jinja2 cannot lex goes to
standard error as `unlexed: PATH`. docs/how-to/reproduce-figures.md
defines the units and what reading one means.

With --check, each FILE must hold every heading and table as printed: one
that does not is named on standard error, and the exit status is 1.
"""

import argparse
import bisect
import itertools
import re
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

import jinja2
import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "conform"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "else-view"))
import else_view
import projects
import trees

import conform

HERE = Path(__file__).resolve().parent
# Each set's projects, and its heading's words.
SETS = {"corpus": (HERE / "corpus.tsv", "Tuned"),
        "heldout": (HERE / "heldout.tsv", "Held out")}
# Each family's plain parser, and its heading's word.
FAMILIES = {"standard": ("plain", "standard"),
            "snowflake": ("snowflake-plain", "Snowflake")}
# At most four workers, as the repository's rules say.
WORKERS = 4
# The rows, by unit, and the columns.
ROWS = {"files": "Files", "lines": "Lines", "macros": "Macros", "ctes": "CTEs",
        "queries": "Queries"}
COLUMNS = ("tree-sitter-sql", "plain", "as is", "`fix`", "`fix --set-blocks`")
# The columns of our Jinja parser, by whether `fix` wraps set blocks, or
# None for the files as they are.
FIXES = {"as is": None, "`fix`": False, "`fix --set-blocks`": True}
# A CTE's name, and a query's keyword, in the text that Jinja leaves; the
# quantifiers possessive, so that a long blanked run costs linear time.
CTE = re.compile(rb"(?:^[ \t]*+|\bwith(?:\s++recursive\b)?\s*+|,\s*+)"
                 rb"([A-Za-z_]\w*+)\s++as\s*+\(", re.IGNORECASE | re.MULTILINE)
SELECT = re.compile(rb"\bselect\b", re.IGNORECASE)
# Jinja2's tokens that open what is blanked, and those that close it; of
# `raw`, its two tags alone.
OPENING = {"block_begin", "variable_begin", "comment_begin"}
CLOSING = {"block_end", "variable_end", "comment_end"}
RAW = {"raw_begin", "raw_end"}
# The blocks that dbt makes a macro of, by their first word, and their ends.
DEFINITIONS = {"macro": "endmacro", "test": "endtest",
               "materialization": "endmaterialization"}
# A query's keyword and its clause, ours then tree-sitter-sql's.
QUERY = {False: ("select", "select_clause"), True: ("keyword_select", "select")}
_parsers: dict[str, tree_sitter.Parser] = {}


class Units(NamedTuple):
    """A file's units: spans of lines and macros, starts of CTEs and queries.

    The last three are None where Jinja2 cannot lex the file.
    """

    lines: list[tuple[int, int]]
    macros: list[tuple[int, int]] | None
    ctes: list[int] | None
    queries: list[int] | None


def tokens(source: bytes) -> list[tuple[str, int, int, str]] | None:
    """Return Jinja2's tokens of SOURCE: kind, byte range and value; None if none.

    Jinja2 reads CR LF and a lone CR as LF: each token is found by its value
    from the end of the one before, in the text as Jinja2 reads it, and its
    indices are mapped back to SOURCE's bytes, an end through the character
    before it. A token not found there is a bug, and raises.
    """
    try:
        raw = source.decode()
        lexed = list(conform.ENVIRONMENT.lex(raw))
    except (UnicodeDecodeError, jinja2.TemplateSyntaxError):
        return None
    dropped = {m.start() for m in re.finditer("\r\n", raw)}
    places = [i for i in range(len(raw) + 1) if i not in dropped]
    stops = [0, *(i + 1 for i in places[:-1])]
    text = re.sub("\r\n?", "\n", raw)
    sizes = list(itertools.accumulate((len(c.encode()) for c in raw), initial=0))
    found, at = [], 0
    for _, kind, value in lexed:
        start = text.find(value, at)
        if start < 0:
            message = f"Jinja2's token {value!r} is not in its own text"
            raise ValueError(message)
        at = start + len(value)
        found.append((kind, sizes[places[start]], sizes[stops[at]], value))
    return found


def blanked(source: bytes, found: list[tuple[str, int, int, str]]) -> bytes:
    """Return SOURCE with Jinja's tags, expressions and comments blanked.

    Every byte but a new line, from an opening token to its closing one;
    of `raw`, its tags alone, its body kept as Jinja renders it.
    """
    out = bytearray(source)
    opened = 0
    for kind, start, end, _ in found:
        if kind in OPENING:
            opened = start
        elif kind in CLOSING or kind in RAW:
            first = opened if kind in CLOSING else start
            out[first:end] = re.sub(rb"[^\n]", b" ", source[first:end])
    return bytes(out)


def definitions(found: list[tuple[str, int, int, str]]) -> list[tuple[int, int]]:
    """Return the spans of the macros, tests and materializations, nested ones each.

    A block whose first name is one opens a span, closed by its own end word.
    """
    stack, spans = [], []
    for index, (kind, start, _, _) in enumerate(found):
        if kind != "block_begin":
            continue
        word = next((v for k, _, _, v in found[index + 1:index + 3] if k == "name"), "")
        if word in DEFINITIONS:
            stack.append((start, DEFINITIONS[word]))
        elif stack and word == stack[-1][1]:
            end = next(e for k, _, e, _ in found[index:] if k == "block_end")
            spans.append((stack.pop()[0], end))
    return spans


def units(source: bytes) -> Units:
    """Return SOURCE's units, decision 2 of plan 023."""
    lines, at = [], 0
    for line in source.split(b"\n"):
        if line.strip():
            lines.append((at, at + len(line)))
        at += len(line) + 1
    found = tokens(source)
    if found is None:
        return Units(lines, None, None, None)
    text = blanked(source, found)
    return Units(lines, definitions(found), [m.start(1) for m in CTE.finditer(text)],
                 [m.start() for m in SELECT.finditer(text)])


def spans(root: tree_sitter.Node, *, jinja: bool) -> list[tuple[int, int]]:
    """Return the spans of ROOT's ERROR and MISSING nodes, and with JINJA stray text.

    Stray text is a `loose` node of our grammars, not a command's or a set
    operation's. A MISSING node, of no width, spans the bytes on both sides
    of it, so that it touches its line at a line's end.
    """
    return [(n.start_byte - n.is_missing, max(n.end_byte, n.start_byte + 1))
            for n in trees.nodes(root)
            if n.is_error or n.is_missing or (
                jinja and n.type == "loose" and n.parent.type not in trees.KEEPS_LOOSE)]


def skipped(root: tree_sitter.Node) -> list[tuple[int, int]]:
    """Return the spans of ROOT's skipped branches, which the parser leaves unparsed."""
    return [(n.start_byte, n.end_byte) for n in trees.nodes(root)
            if n.type == "skipped_branch"]


class Reading(NamedTuple):
    """What a grammar reads of a file.

    The starts of its gaps in order and the furthest end reached so far;
    the spans of its first parse's skipped branches, and the tree that
    reads them, the else view's.
    """

    starts: list[int]
    reach: list[int]
    hidden: list[tuple[int, int]]
    view: tree_sitter.Node


def reading(root: tree_sitter.Node, view: tree_sitter.Node,
            unshown: Sequence[tuple[int, int]], *, jinja: bool) -> Reading:
    """Return what ROOT reads, its skipped branches read by VIEW.

    VIEW is the else view's tree, which leaves out the bytes of UNSHOWN. In
    a skipped branch of ROOT, the gaps are VIEW's: its errors and stray
    text, its own skipped branches, and what it leaves out, as an `elif`
    branch.
    """
    hidden = skipped(root)
    unseen = [*spans(view, jinja=jinja), *skipped(view), *unshown] if hidden else []
    clipped = [(max(a, s), min(b, e)) for a, b in unseen for s, e in hidden
               if a < e and s < b]
    found = sorted([*spans(root, jinja=jinja), *clipped])
    reach = itertools.accumulate((end for _, end in found), max)
    return Reading([start for start, _ in found], list(reach), hidden, view)


def else_reading(source: bytes, parser: tree_sitter.Parser
                 ) -> tuple[tree_sitter.Node, list[tuple[int, int]]]:
    """Return the else view's tree of SOURCE by PARSER, and what it leaves out.

    Each cut of docs/else-view.md, from a block's opening tag to its `else`
    tag, but for that tag, which is structure rather than text left unread.
    """
    blocks = else_view.blocks(else_view.tags(source), len(source))
    cut = else_view.cuts(blocks)
    starts = {tag.end: tag.start for block in blocks for tag in block.branches
              if tag.word == b"else"}
    tree = parser.parse(else_view.blank(source, cut)).root_node
    return tree, [(start, starts[end]) for start, end in cut]


def touched(seen: Reading, start: int, end: int) -> bool:
    """Say whether a gap of SEEN touches the span [START, END)."""
    index = bisect.bisect_left(seen.starts, max(end, start + 1))
    return index > 0 and seen.reach[index - 1] > start


def clear(node: tree_sitter.Node | None) -> bool:
    """Say whether no ERROR holds NODE."""
    while node is not None:
        if node.is_error:
            return False
        node = node.parent
    return True


def cte(root: tree_sitter.Node, at: int, *, external: bool) -> bool:
    """Say whether a `cte` is named at AT, under no ERROR."""
    node = root.descendant_for_byte_range(at, at + 1)
    while node is not None and node.type != "cte":
        node = node.parent
    if node is None or not clear(node):
        return False
    name = next((c for c in node.named_children if c.type == "identifier"), None) \
        if external else node.child_by_field_name("name")
    return name is not None and name.start_byte == at


def query(root: tree_sitter.Node, at: int, *, external: bool) -> bool:
    """Say whether the `select` at AT is a select clause's keyword, under no ERROR."""
    node = root.descendant_for_byte_range(at, at + len(b"select"))
    keyword, clause = QUERY[external]
    return node is not None and node.type == keyword and node.parent is not None \
        and node.parent.type == clause and clear(node)


# How a hit of each unit is read.
READERS = {"ctes": cte, "queries": query}


def read(found: Units, root: tree_sitter.Node, *, external: bool,
         view: tree_sitter.Node | None = None,
         unshown: Sequence[tuple[int, int]] = ()) -> dict[str, tuple[int, int]]:
    """Return per unit the units read and the units present, FOUND.

    ROOT is the first parse; VIEW the else view's, which leaves UNSHOWN
    out, reads its skipped branches; without VIEW, they are unread.
    EXTERNAL for tree-sitter-sql, which has no stray text.
    """
    seen = reading(root, root if view is None else view, unshown, jinja=not external)
    counts = {"files": (int(not root.has_error), 1),
              "lines": (sum(not touched(seen, a, b) for a, b in found.lines),
                        len(found.lines))}
    if found.macros is None:
        return counts
    counts["macros"] = (sum(not touched(seen, a, b) for a, b in found.macros),
                        len(found.macros))
    for unit, reader in READERS.items():
        hits = getattr(found, unit)
        counts[unit] = (sum(reader(seen.view if any(s <= at < e for s, e in seen.hidden)
                                   else root, at, external=external) for at in hits),
                        len(hits))
    return counts


def cell(got: int, present: int, count: int) -> str:
    """Return a table's cell: GOT read of PRESENT, which says itself if not COUNT."""
    share = f"{100 * got / present:.1f}%" if present else "-"
    total = "" if present == count else f" of {present:,}"
    return f"{got:,}{total} ({share})"


def table(columns: dict[str, dict[str, tuple[int, int]]]) -> str:
    """Return the Markdown table of COLUMNS: per column, per unit, read and present.

    Count is the units of the files as they are, as read as is; the columns
    are padded to their widest cell.
    """
    rows = [["Unit", "Count", *COLUMNS]]
    for unit, label in ROWS.items():
        count = columns["as is"].get(unit, (0, 0))[1]
        rows.append([label, f"{count:,}",
                     *(cell(*columns[c].get(unit, (0, 0)), count) for c in COLUMNS)])
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    rule = "|".join(["-" * (widths[0] + 2)] + [f"{'-' * (w + 1)}:" for w in widths[1:]])
    lines = ["| " + " | ".join(c.ljust(w) for c, w in zip(row, widths, strict=True))
             + " |" for row in rows]
    return "\n".join([lines[0], f"|{rule}|", *lines[1:]]) + "\n"


def start(sql: str) -> None:
    """Load the parsers in a worker: tree-sitter-sql from SQL, and ours."""
    _parsers["sql"] = tree_sitter.Parser(trees.language(sql))
    for family, (plain, _) in FAMILIES.items():
        _parsers[family] = tree_sitter.Parser(trees.language(family))
        _parsers[plain] = tree_sitter.Parser(trees.language(plain))


def row(item: tuple[Path, str]) -> tuple[bool, dict[tuple[str, str], dict]]:
    """Return whether a file went unlexed, and per family and column its counts."""
    folder, relative = item
    source = (folder / relative).read_bytes()
    inside = conform.within(folder / relative)
    found = {source: units(source)}
    sql = read(found[source], _parsers["sql"].parse(source).root_node, external=True)
    jinja = {family: _parsers[family] for family in FAMILIES}
    out = {}
    for family, (plain, _) in FAMILIES.items():
        out[family, "tree-sitter-sql"] = sql
        tree = _parsers[plain].parse(source).root_node
        out[family, "plain"] = read(found[source], tree, external=False)
        for column, blocks in FIXES.items():
            text = source if blocks is None else conform.repair(
                source, inside, jinja, family, set_blocks=blocks)[0]
            if text not in found:
                found[text] = units(text)
            tree = _parsers[family].parse(text).root_node
            view, unshown = else_reading(text, _parsers[family])
            out[family, column] = read(found[text], tree, external=False,
                                       view=view, unshown=unshown)
    return found[source].macros is None, out


def measure(name: str, folder: Path, sql: Path) -> dict[tuple[str, str], dict]:
    """Return the set NAME's counts per family and column; report unlexed files."""
    items = [(folder, path) for _, path in projects.files(folder, SETS[name][0])]
    totals: dict[tuple[str, str], dict[str, list[int]]] = {}
    with ProcessPoolExecutor(WORKERS, initializer=start, initargs=(str(sql),)) as pool:
        for (base, relative), (unlexed, out) in zip(
                items, pool.map(row, items, chunksize=8), strict=True):
            if unlexed:
                sys.stderr.write(f"unlexed: {base / relative}\n")
            for key, counts in out.items():
                for unit, pair in counts.items():
                    total = totals.setdefault(key, {}).setdefault(unit, [0, 0])
                    total[0], total[1] = total[0] + pair[0], total[1] + pair[1]
    return totals


def main() -> int:
    """Print the four tables; return 1 if a FILE to check lacks one, else 0."""
    parser = argparse.ArgumentParser(
        usage="%(prog)s CORPUS HELDOUT SQL [--check FILE...]")
    parser.add_argument("inputs", nargs=len(SETS) + 1, type=Path,
                        metavar=("CORPUS", "HELDOUT", "SQL"))
    parser.add_argument("--check", nargs="+", default=[], type=Path, metavar="FILE")
    arguments = parser.parse_args()
    corpus, heldout, sql = arguments.inputs
    trees.language(str(sql))  # built once, before the workers load it
    blocks = []
    for name, folder in (("corpus", corpus), ("heldout", heldout)):
        totals = measure(name, folder, sql)
        for family, (_, word) in FAMILIES.items():
            columns = {c: {u: tuple(p) for u, p in totals[family, c].items()}
                       for c in COLUMNS}
            heading = f"### {SETS[name][1]}, {word} family"
            blocks.append((heading, f"{heading}\n\n{table(columns)}\n"))
    sys.stdout.write("".join(block for _, block in blocks))
    texts = {path: path.read_text(encoding="utf-8") for path in arguments.check}
    lacking = [f"{path}: lacks the table under {heading!r}\n"
               for path, text in texts.items() for heading, block in blocks
               if block not in text]
    sys.stderr.writelines(lacking)
    return int(bool(lacking))


if __name__ == "__main__":
    sys.exit(main())

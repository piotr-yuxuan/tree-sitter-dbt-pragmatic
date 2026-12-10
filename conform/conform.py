#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Report the dbt files that the grammar cannot read; fix the few a text edit fixes.

Usage: conform.py check [--family F] [--library-dir DIR] [--exclude GLOB]... PATH...
       conform.py fix [--set-blocks] [--diff] [the same options] PATH...
       conform.py rules

PATH is a file, or a folder walked for .sql files, target/, dbt_packages/,
logs/ and .git/ left out. For each file that the project's family,
standard by default, cannot parse, `check` prints a line at its first
error, its column counted in characters from 1:

    PATH:LINE:COLUMN: SEVERITY: MESSAGE [RULE]

It exits 1 if a line is a warning, else 0, and 2 on a usage or
environment error. `fix` edits what is mechanical and renders the same,
prints a note per edit, then what `check` prints of the files as written,
and exits as `check` would; with --diff, it prints a unified diff alone,
writes nothing and exits as `check` would on the files as they are.
--set-blocks also wraps a set block of text in `raw`. `rules` prints a line
per rule: its id, class, severity and fix, apart by tabs.
docs/reference/conform.md says more.
"""

import argparse
import ctypes
import difflib
import fnmatch
import functools
import json
import os
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from types import EllipsisType
from typing import ClassVar, NamedTuple

import jinja2
import jinja2.ext
import tree_sitter
from jinja2 import nodes

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "else-view"))
import else_view  # the repository's tag scanner, tested by its own suite

ROOT = Path(__file__).resolve().parent.parent

# The guide that each diagnostic points to, from the root of the repository.
HOWTO = "docs/how-to/tune-a-project.md"
# Each family's library in dist/VERSION/, by its name in the grammar.
LIBRARIES = {"standard": "dbt_pragmatic", "snowflake": "dbt_pragmatic_snowflake"}
OTHER = {"standard": "snowflake", "snowflake": "standard"}
# Folders a walk leaves out: dbt's output, installed packages, logs, git's.
SKIPPED = {"target", "dbt_packages", "logs", ".git"}
# The grammar's Jinja nodes, each read as one unit; a comment too.
JINJA_UNITS = frozenset({
    "jinja_expression", "jinja_tag", "jinja_block_tag", "jinja_if_tag",
    "jinja_set_tag", "jinja_for_tag", "jinja_do_tag", "jinja_comment",
    "skipped_branch", "jinja_raw", "comment", "templated_comment",
})
# Units that render nothing where they stand: every Jinja unit but `{{ }}`.
SILENT = JINJA_UNITS - {"jinja_expression"}
# Valid SQL that the grammar lacks, by the words at the first error: each
# unit spelt by its type or its parent's where TYPED names it, else by its
# text in lower case.
TYPED = {"string", "number", "jinja_expression", "quoted_identifier"}
GAPS = {
    "fetch first": re.compile(r"\bfetch (first|next)\b"),
    "connect by": re.compile(r"\b(connect by|start with)\b"),
    "interval <expression>": re.compile(
        r"\binterval (?!string\b|number\b|jinja_expression\b)\S"),
    "BigQuery ML's model `x`": re.compile(r"\bmodel quoted_identifier\b"),
}
# T-SQL's `select top (n)`, which the grammar reads as a call to `top`.
TOP = re.compile(r"^select top \(")
# What a set block's body starts with when the grammar reads it as SQL.
QUERY_NODES = {"with_clause", "command", "set_operation", "values_clause"}
# Data in a set block: a YAML key, an apostrophe inside a word, or a run of
# five words of which at most half are SQL's.
SIGNS = {"YAML": re.compile(r"(?m)^\s*-?\s*[A-Za-z_][\w-]*:(\s|$)"),
         "an apostrophe in a word": re.compile(r"[A-Za-z]'[a-z]")}
WORD_RUN = re.compile(r"\b[A-Za-z]+(?: [A-Za-z]+){4,}\b")
SQL_WORDS = {
    "select", "from", "where", "and", "or", "not", "on", "by", "when", "then",
    "else", "in", "is", "like", "between", "having", "as", "join", "set", "case",
    "using", "distinct", "null", "true", "false", "group", "order", "union", "all",
    "left", "right", "inner", "outer", "cross", "full", "with", "into", "table",
    "exists", "asc", "desc", "for", "to", "of", "end",
}
SQL_WORD = re.compile(rf"\b(?:{'|'.join(sorted(SQL_WORDS))})\b", re.IGNORECASE)
# The tags that open and close a definition in a macro file, by word.
DEFINITIONS = {b"macro": 1, b"endmacro": -1, b"test": 1, b"endtest": -1,
               b"materialization": 1, b"endmaterialization": -1,
               b"snapshot": 1, b"endsnapshot": -1}
# The words of the tags where a statement starts or ends, besides set blocks.
BOUNDARY_WORDS = DEFINITIONS.keys() | {b"endset", b"call", b"endcall"}
# The class of a bracket whose two sides stand under different conditions.
UNPAIRED = "benign or bug"
# The innermost conditions of a bracket's two sides that pair them in a loop.
LOOP_ENDS = tuple((nodes.Getattr(nodes.Name("loop", "load"), end, "load"), True)
                  for end in ("first", "last"))
# The class of a note that `fix` prints per edit.
FIXED = "fixed"
# The most edits `fix` makes to one file.
MAX_EDITS = 10


class DbtBlocks(jinja2.ext.Extension):
    """dbt's `test`, `materialization` and `snapshot` blocks, parsed as macros."""

    tags: ClassVar[set[str]] = {"test", "materialization", "snapshot"}

    def parse(self, parser: jinja2.parser.Parser) -> nodes.Macro:
        """Return the block as a macro named after its tag; skip its head."""
        token = next(parser.stream)
        while parser.stream.current.type != "block_end":
            next(parser.stream)
        body = parser.parse_statements((f"name:end{token.value}",), drop_needle=True)
        return nodes.Macro(token.value, [], [], body, lineno=token.lineno)


ENVIRONMENT = jinja2.Environment(
    extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols", DbtBlocks],
    keep_trailing_newline=True,
    autoescape=jinja2.select_autoescape(default_for_string=False))


class CommandError(Exception):
    """A usage or environment error, reported with exit status 2."""


class Finding(NamedTuple):
    """What a rule found at a failing file's first error.

    OFFSET is where it is reported, the first error's start; WHERE is what
    a fix edits, -1 for none.
    """

    rule: str
    klass: str
    note: str
    offset: int
    where: int = -1


class Rule(NamedTuple):
    """A rule: its class, severity, fix, the guide's section, its test."""

    klass: str
    severity: str
    fix: str
    section: str
    match: Callable[["Site"], Finding | None] | None


def nodes_of(node: tree_sitter.Node) -> Iterator[tree_sitter.Node]:
    """Yield NODE and every node under it, named or not, in preorder."""
    cursor = node.walk()
    while True:
        yield cursor.node
        if cursor.goto_first_child():
            continue
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return


def first_error(root: tree_sitter.Node) -> tree_sitter.Node | None:
    """Return ROOT's first ERROR or MISSING node, followed down, or None.

    The first in preorder, as `tree-sitter parse --cst` lists them, then its
    first such descendant, and so on.
    """
    found = next((n for n in nodes_of(root) if n.is_error or n.is_missing), None)
    while found is not None:
        deeper = next((n for n in nodes_of(found)
                       if n != found and (n.is_error or n.is_missing)), None)
        if deeper is None:
            return found
        found = deeper
    return None


def position(source: bytes, offset: int) -> tuple[int, int]:
    """Return the line and the column of OFFSET in SOURCE, from 1, in characters."""
    start = source.rfind(b"\n", 0, offset) + 1
    column = len(source[start:offset].decode(errors="replace")) + 1
    return source.count(b"\n", 0, offset) + 1, column


def template(source: bytes) -> nodes.Template:
    """Return Jinja2's tree of SOURCE, an empty one where Jinja2 cannot parse it."""
    try:
        return ENVIRONMENT.parse(source.decode())
    except (jinja2.TemplateSyntaxError, UnicodeDecodeError):
        return nodes.Template([])


def units(root: tree_sitter.Node) -> list[tree_sitter.Node]:
    """Return ROOT's leaves in order, each Jinja node and comment as one unit."""
    found = []
    cursor = root.walk()
    descend = True
    while True:
        node = cursor.node
        if descend and (node.type in JINJA_UNITS or node.child_count == 0):
            found.append(node)
            descend = False
        if descend and cursor.goto_first_child():
            continue
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return found
        descend = True


def before(node: tree_sitter.Node) -> Iterator[tree_sitter.Node]:
    """Yield what precedes NODE, nearest first, up to the root.

    Its earlier siblings, then its parent, the parent's earlier siblings,
    and so on.
    """
    while node is not None:
        sibling = node.prev_sibling
        while sibling is not None:
            yield sibling
            sibling = sibling.prev_sibling
        node = node.parent
        if node is not None:
            yield node


def pair(source: bytes, found: list[nodes.Node], offsets: list[int]
         ) -> dict[int, nodes.Node]:
    """Return each of OFFSETS paired with a node of FOUND, by line then order.

    FOUND are Jinja2's nodes of one kind, OFFSETS the starts of the grammar's
    nodes of that kind, both in the order of the text; a line where their
    counts differ pairs nothing (decision 2).
    """
    lines: dict[int, tuple[list, list]] = {}
    for node in found:
        lines.setdefault(node.lineno, ([], []))[0].append(node)
    for offset in offsets:
        lines.setdefault(position(source, offset)[0], ([], []))[1].append(offset)
    return {offset: node for jinja, grammar in lines.values()
            if len(jinja) == len(grammar)
            for node, offset in zip(jinja, grammar, strict=True)}


def polarity(test: nodes.Node, *, holds: bool) -> tuple[nodes.Node, bool]:
    """Return TEST and HOLDS with every leading `not` removed into HOLDS."""
    while isinstance(test, nodes.Not):
        test, holds = test.node, not holds
    return test, holds


class Site:
    """A failing file as the rules read it.

    The project's family's tree and its first error, the other family's
    tree, Jinja2's tree, and the else view's tags and blocks; a Jinja2 node
    is joined to the grammar's node of its kind by line, then by order.
    """

    def __init__(self, source: bytes, path: str,
                 parsers: dict[str, tree_sitter.Parser], family: str,
                 root: tree_sitter.Node) -> None:
        """Read SOURCE at PATH, whose tree with FAMILY is ROOT, a failing one."""
        self.source, self.path, self.root = source, path, root
        self.node = first_error(root)
        self.family, self.parsers = family, parsers
        self.parser = parsers[family]
        self.other = parsers[OTHER[family]].parse(source).root_node
        # Snowflake's family fails where the standard one reads the file.
        self.dialect = family == "snowflake" and first_error(self.other) is None
        self.tree = template(source)
        tags = else_view.tags(source)
        self.words = {tag.start: tag for tag in tags}
        self.blocks = else_view.blocks(tags, len(source))
        self.units = units(root)

    @functools.cached_property
    def ifs(self) -> list[tuple[nodes.If | None, else_view.Block]]:
        """Each `if` block in order, with Jinja2's `If`, None where none pairs."""
        starts = {b.opening.start: b for b in self.blocks if b.opening.word == b"if"}
        found = list(self.tree.find_all(nodes.If))
        elifs = {id(e) for n in found for e in n.elif_}
        opening = [n for n in found if id(n) not in elifs]
        paired = pair(self.source, opening, list(starts))
        return [(paired.get(start), block) for start, block in sorted(starts.items())]

    @functools.cached_property
    def sets(self) -> dict[int, nodes.AssignBlock]:
        """Each set block's `AssignBlock`, by its tag's start."""
        starts = [n.start_byte for n in nodes_of(self.root)
                  if n.type == "jinja_block_tag" and n.start_byte in self.words
                  and self.words[n.start_byte].word == b"set"]
        return pair(self.source, list(self.tree.find_all(nodes.AssignBlock)), starts)

    @functools.cached_property
    def conditionals(self) -> dict[int, tuple[nodes.CondExpr, tree_sitter.Node]]:
        """Each `{{ a if c }}` that holds nothing else, by its start.

        Jinja2's `CondExpr`, and the grammar's `jinja_expression`.
        """
        found = [n for n in nodes_of(self.root) if n.type == "jinja_conditional"]
        paired = pair(self.source, list(self.tree.find_all(nodes.CondExpr)),
                      [n.start_byte for n in found])
        return {n.parent.start_byte: (paired[n.start_byte], n.parent) for n in found
                if n.start_byte in paired and n.parent.type == "jinja_expression"
                and n.parent.named_children == [n]}

    def scope(self, node: tree_sitter.Node) -> tuple[list, tree_sitter.Node | None]:
        """Return NODE and what precedes it in its statement, and its boundary.

        What precedes comes nearest first; the boundary is None at the
        file's start. `;` is a boundary, and the tag of a set block, a
        macro, a call or a dbt block, and their end tags.
        """
        seen = []
        for found in [node, *before(node)]:
            tag = self.words.get(found.start_byte)
            tag = tag if found.type in JINJA_UNITS else None
            if found.type == ";" or (tag is not None and (
                    tag.word in BOUNDARY_WORDS or found.start_byte in self.sets)):
                return seen, found
            seen.append(found)
        return seen, None

    def end_tag(self, block: else_view.Block) -> else_view.Tag | None:
        """Return BLOCK's end tag, the tag that ends where BLOCK ends."""
        return next((t for t in self.words.values() if t.end == block.end), None)

    def condition_at(self, offset: int, *inner: tuple) -> tuple | EllipsisType:
        """Return the conditions under which OFFSET renders, outermost first.

        Each `for` block around it by its start, each `if` block by its test
        without a leading `not` and whether the test holds there; then
        INNER. Ellipsis in an `elif` branch, a `for`'s `else`, or a block
        that Jinja2's tree does not pair.
        """
        paired = {b.opening.start: n for n, b in self.ifs}
        chain = []
        for block in self.blocks:
            if not block.opening.end <= offset < block.end:
                continue
            passed = [t.word for t in block.branches if t.end <= offset]
            node = paired.get(block.opening.start)
            if block.opening.word == b"for" and not passed:
                chain.append(block.opening.start)
            elif node is None or b"elif" in passed:
                return Ellipsis
            else:
                chain.append(polarity(node.test, holds=not passed))
        return (*chain, *inner)


def matched(site: Site, rule: str, note: str, where: int = -1,
            klass: str | None = None) -> Finding:
    """Return RULE's finding at SITE's first error, NOTE saying what it saw."""
    return Finding(rule, klass or RULES[rule].klass, note, site.node.start_byte, where)


def anchor(site: Site) -> tree_sitter.Node:
    """Return where a walk back to the first error's statement starts.

    A MISSING node's parent, whose construct it closes, unless the root;
    else the error's first leaf in the text.
    """
    if site.node.is_missing:
        parent = site.node.parent
        return parent if parent.parent is not None else site.node
    return next((n for n in nodes_of(site.node)
                 if n.child_count == 0 and not n.is_missing), site.node)


def region(site: Site) -> list[tree_sitter.Node]:
    """Return the units of the first error, then the first unit that renders after.

    Error recovery puts the cause inside a wide ERROR, or just after it.
    """
    start, end = site.node.start_byte, site.node.end_byte
    inside = [u for u in site.units if start <= u.start_byte < end]
    after = next((u for u in site.units
                  if u.type not in SILENT and u.start_byte >= end), None)
    return inside + ([after] if after is not None and after not in inside else [])


def spelt(found: list[tree_sitter.Node]) -> str:
    """Return the units FOUND as words: a TYPED type, its own or its parent's.

    A unit of no TYPED type is spelt by its text, in lower case.
    """
    return " ".join(next((t for t in (u.type, u.parent.type) if t in TYPED), None)
                    or u.text.decode(errors="replace").lower()
                    for u in found if u.type not in SILENT)


def set_block(site: Site) -> tuple[nodes.AssignBlock, tree_sitter.Node] | None:
    """Return the set block whose body holds the first error, and its tag, if any."""
    _, start = site.scope(anchor(site))
    block = site.sets.get(start.start_byte) if start is not None else None
    return None if block is None else (block, start)


def sql_body(tag: tree_sitter.Node) -> bool:
    """Say whether the grammar reads the body after TAG, a set block's, as SQL."""
    first = tag.next_named_sibling
    while first is not None and first.type in SILENT:
        first = first.next_named_sibling
    return first is not None and (first.type in QUERY_NODES or (
        first.type == "select_clause" and first.children[0].type == "select"))


def body_text(block: nodes.AssignBlock) -> tuple[str, bool]:
    """Return the text of BLOCK's body outside its Jinja, and whether it holds none."""
    data = [n for o in block.body for n in getattr(o, "nodes", [o])]
    text = "".join(n.data for n in data if isinstance(n, nodes.TemplateData))
    return text, all(isinstance(n, nodes.TemplateData) for n in data)


class Bracket(NamedTuple):
    """The bracket at a first error.

    SIGN is 1 for a stray `)`, -1 for a MISSING one; OPENED and CLOSED,
    where its `(` and its `)` stand; OTHER, the conditions of its side in
    the SQL, as Site.condition_at gives them.
    """

    sign: int
    opened: int
    closed: int
    other: tuple | EllipsisType


def bracket_error(site: Site) -> Bracket | None:
    """Return the bracket at SITE's first error, if it is one.

    A MISSING `)`, its `(` the opener of the construct it closes; or a `)`
    that the parser left in an ERROR of the error's region, its `(` at 0.
    """
    node = site.node
    if node.is_missing and node.type == ")":
        opener = next((c for c in node.parent.children if c.type.endswith("(")), None)
        start = opener.start_byte if opener else node.parent.start_byte
        return Bracket(-1, start, node.start_byte, site.condition_at(start))
    stray = next((u for u in region(site)
                  if u.type == ")" and u.parent.type == "ERROR"), None)
    if stray is None:
        return None
    return Bracket(1, 0, stray.start_byte, site.condition_at(stray.start_byte))


def judged(site: Site, rule: str, note: str, where: int,
           sides: tuple[tuple | EllipsisType, tuple | EllipsisType]) -> Finding:
    """Return RULE's finding for a bracket whose `(` and `)` render under SIDES.

    Paired, benign: the same conditions, every `if` and `for` around each,
    or the same but for `loop.first` and `loop.last` innermost, inside a
    `for`. Otherwise the how-to's "benign or bug".
    """
    opener, closer = sides
    known = Ellipsis not in sides
    ends = known and opener[-1:] + closer[-1:] == LOOP_ENDS \
        and opener[:-1] == closer[:-1] and any(isinstance(c, int) for c in opener)
    if known and (opener == closer or ends):
        return matched(site, rule, note, where, "benign")
    return matched(site, rule, f"{note}; its two sides render under different"
                   " conditions: render each branch", -1, UNPAIRED)


def strings(node: nodes.CondExpr) -> list[tuple[str, bool]]:
    """Return NODE's values, `'a' if c else 'b'`, each with the test's truth.

    None unless each value is a constant string.
    """
    values = [(node.expr1, True), (node.expr2, False)]
    values = [(v, holds) for v, holds in values if v is not None]
    if not all(isinstance(v, nodes.Const) and isinstance(v.value, str)
               for v, _ in values):
        return []
    return [(v.value, holds) for v, holds in values]


def jinja_floor_division(site: Site) -> Finding | None:
    """Match Jinja's `//`, which Snowflake's family reads as a comment."""
    if not site.dialect:
        return None
    last = site.node.end_point.row + 1
    found = [n.lineno for n in site.tree.find_all(nodes.FloorDiv) if n.lineno <= last]
    if not found:
        return None
    return matched(site, "jinja-floor-division",
                   f"Jinja's `//` at line {found[0]}, a comment to Snowflake's family")


def dialect_escape(site: Site) -> Finding | None:
    """Match a backslash in a SQL string, an escape to Snowflake's family."""
    if not site.dialect:
        return None
    row = anchor(site).start_point.row
    if not any(n.type == "string" and n.start_point.row <= row <= n.end_point.row
               and b"\\" in n.text for n in nodes_of(site.other)):
        return None
    return matched(site, "dialect-escape", "a backslash in a string, an escape to"
                   " Snowflake's family; the standard family reads the file")


def statement(site: Site) -> Finding | None:
    """Match a statement other than a query: a command opens it."""
    seen, _ = site.scope(anchor(site))
    command = next((n for n in seen if n.type == "command"), None)
    if command is None:
        return None
    word = command.children[0].text.lower().decode(errors="replace")
    return matched(site, "statement", f"a `{word}` statement")


def grammar_gap(site: Site) -> Finding | None:
    """Match valid SQL that the grammar lacks, at the error or at its select's head."""
    words = spelt(region(site))
    name = next((n for n, pattern in GAPS.items() if pattern.search(words)), None)
    clause = next((n for n in [site.node, *before(site.node)]
                   if n.type == "select_clause"), None)
    if name is None and clause is not None and TOP.search(spelt(units(clause)[:3])):
        name = "select top (expression)"
    return None if name is None else matched(site, "grammar-gap", f"`{name}`")


def fixture(site: Site) -> Finding | None:
    """Match a test's expected output: a set block of SQL that an assertion reads."""
    found = set_block(site)
    if found is None or "tests" not in PurePosixPath(site.path).parts \
            or not sql_body(found[1]):
        return None
    name = getattr(found[0].target, "name", None)
    for call in site.tree.find_all(nodes.Call):
        callee = getattr(call.node, "name", getattr(call.node, "attr", ""))
        if "assert" in callee and name in {n.name for n in call.find_all(nodes.Name)}:
            return matched(site, "fixture", f"`{name}` is asserted, a test's expected"
                           " output")
    return None


def set_block_data(site: Site) -> Finding | None:
    """Match prose, a message or YAML in a set block, read as a select list."""
    found = set_block(site)
    if found is None or sql_body(found[1]):
        return None
    text, plain = body_text(found[0])
    signs = [name for name, pattern in SIGNS.items() if pattern.search(text)]
    signs += ["prose" for run in WORD_RUN.findall(text)
              if 2 * len(SQL_WORD.findall(run)) <= len(run.split())]
    if not signs:
        return None
    line = found[1].start_point.row + 1
    jinja = "no Jinja in it" if plain else "Jinja in it"
    return matched(site, "set-block-data", f"{signs[0]} in the set block at line"
                   f" {line}, {jinja}", found[1].start_byte)


def stray_closer(site: Site) -> Finding | None:
    """Match a `}` or `%}` outside any macro of a file in the project's `macros/`.

    dbt reads such a file for its macros and never renders the text between
    them; the tags give the depth of macros and dbt blocks at the stray.
    The path is the file's within its project, as `within` gives it.
    """
    if PurePosixPath(site.path).parts[:1] != ("macros",):
        return None
    strays = [u.start_byte for u in region(site) if u.type == "}"]
    outside = [s for s in strays if not sum(
        DEFINITIONS.get(t.word, 0) for t in site.words.values() if t.end <= s)]
    if not outside:
        return None
    return matched(site, "stray-closer", "a stray closer outside any macro",
                   outside[0])


def bracket_in_string(site: Site) -> Finding | None:
    """Match a bracket in a string of `{{ 'x (' if c }}`, its other side in SQL."""
    bracket = bracket_error(site)
    if bracket is None:
        return None
    found = [(start, site.condition_at(start, polarity(node.test, holds=holds)))
             for start, (node, _) in site.conditionals.items()
             for value, holds in strings(node)
             if bracket.opened <= start < bracket.closed
             and bracket.sign * (value.count("(") - value.count(")")) > 0]
    if not found:
        return None
    start, side = found[-1]
    note = f"a bracket in the string at line {position(site.source, start)[0]}"
    # The `(`'s side first: the string's for a stray `)`, else the SQL's.
    return judged(site, "bracket-in-string", note, start,
                  (side, bracket.other)[::bracket.sign])


def brackets(found: list[tree_sitter.Node], start: int, end: int) -> int:
    """Return how many more `(` than `)` the units FOUND hold in [START, END).

    A unit whose type ends in `(`, as `as (` does, opens one; MISSING ones
    are not in the text.
    """
    inside = [u.type for u in found
              if start <= u.start_byte < end and not u.is_missing]
    return sum(t.endswith("(") for t in inside) - inside.count(")")


def bracket_in_else(site: Site) -> Finding | None:
    """Match a bracket in an `else` branch, which the parser skips."""
    bracket = bracket_error(site)
    if bracket is None:
        return None
    blank = else_view.blank(site.source, else_view.cuts(site.blocks))
    viewed = units(site.parser.parse(blank).root_node)
    found = []
    for node, block in site.ifs:
        end = site.end_tag(block)
        if node is None or [t.word for t in block.branches] != [b"else"] \
                or end is None or not (
                bracket.opened <= block.opening.start < block.branches[0].end
                <= bracket.closed):
            continue
        middle = block.branches[0]
        change = brackets(viewed, middle.end, end.start) - \
            brackets(site.units, block.opening.end, middle.start)
        if bracket.sign * change > 0:
            found.append((block, site.condition_at(middle.end)))
    if not found:
        return None
    block, side = found[-1]
    middle = block.branches[0].start
    note = f"a bracket in the `else` at line {position(site.source, middle)[0]}"
    return judged(site, "bracket-in-else", note, block.opening.start,
                  (side, bracket.other)[::bracket.sign])


def mark(text: bytes) -> bytes:
    """Return the trim mark, `-` or `+`, that TEXT is, else nothing."""
    return text if text in {b"-", b"+"} else b""


def delete_closer(site: Site, where: int) -> tuple[int, int, bytes] | str:
    """Delete the stray `}` at WHERE, and a `%` right before it."""
    start = next((u.start_byte for u in site.units
                  if u.type == "%" and u.end_byte == where), where)
    return start, where + 1, b""


def string_to_if(site: Site, where: int) -> tuple[int, int, bytes] | str:
    """Write the `{{ 'a' if c else 'b' }}` at WHERE as an `if` block.

    The value with the bracket goes first, in the branch that the parser
    reads; the values are Jinja2's, decoded; the condition is the grammar's
    text. Jinja2 must read the block as the expression's test and values,
    as text: a value that holds a Jinja delimiter is refused.
    """
    node, unit = site.conditionals[where]
    texts = [value for value, _ in strings(node)]
    condition, test = unit.named_children[0].child_by_field_name("condition"), node.test
    if node.expr2 is not None and texts[0].count("(") == texts[0].count(")") \
            and isinstance(test, nodes.Not):
        condition = condition.child_by_field_name("operand") or condition
        test, texts = test.node, texts[::-1]
    text = (b"{%" + mark(unit.children[0].text[2:]) + b" if " + condition.text
            + b" %}" + "{% else %}".join(texts).encode() + b"{% endif "
            + mark(unit.children[-1].text[:-2]) + b"%}")
    branches = [[nodes.Output([nodes.TemplateData(t)])] if t else []
                for t in [*texts, ""][:2]]
    if template(text).body != [nodes.If(test, branches[0], [], branches[1])]:
        return "Jinja2 reads the `if` block otherwise"
    return unit.start_byte, unit.end_byte, text


def swap_else(site: Site, where: int) -> tuple[int, int, bytes] | str:
    """Swap the branches of the `if` block at WHERE, its `not` removed.

    `{% if not c %}A{% else %}B{% endif %}` becomes
    `{% if c %}B{% else %}A{% endif %}`; each branch keeps the trim marks
    that touched it. Jinja2 must read the block as the same test, negated,
    and the same branches, swapped.
    """
    node, block = next((n, b) for n, b in site.ifs if b.opening.start == where)
    if node is None:
        return "Jinja2's tree does not pair the `if` block"
    tags = [block.opening, block.branches[0], site.end_tag(block)]
    lefts = [mark(site.source[t.start + 2:t.start + 3]) for t in tags]
    rights = [mark(t.rest.rstrip()[-1:]) for t in tags]
    words = tags[0].rest.rstrip().removesuffix(rights[0]).split(maxsplit=1)
    negated = b"".join(words[1:]).strip() if words[:1] == [b"not"] else b""
    first = site.source[tags[0].end:tags[1].start]
    second = site.source[tags[1].end:tags[2].start]
    text = (b"{%" + lefts[0] + b" if " + negated + b" " + rights[1] + b"%}" + second
            + b"{%" + lefts[2] + b" else " + rights[0] + b"%}" + first
            + b"{%" + lefts[1] + b" endif " + rights[2] + b"%}")
    if not isinstance(node.test, nodes.Not) or template(text).body != [
            nodes.If(node.test.node, node.else_, [], node.body)]:
        return "the test is no `not c` whose `not` alone can be removed"
    return tags[0].start, tags[2].end, text


def wrap_raw(site: Site, where: int) -> tuple[int, int, bytes] | str:
    """Wrap the body of the set block whose tag is at WHERE in `{% raw %}`.

    Only a body of text, no Jinja and no comment, that ends at `endset`;
    its white space stays outside, where the tags' trim marks reach it.
    """
    text, _ = body_text(site.sets[where])
    tags = list(site.words.values())
    index = tags.index(site.words[where])
    end = tags[index + 1] if index + 1 < len(tags) else None
    body = site.source[tags[index].end:end.start] if end else b""
    if end is None or end.word != b"endset" or \
            text.strip() != body.decode(errors="replace").strip():
        return "the body holds Jinja or a comment"
    start = tags[index].end + len(body) - len(body.lstrip())
    stop = end.start - (len(body) - len(body.rstrip()))
    return start, stop, b"{% raw %}" + site.source[start:stop] + b"{% endraw %}"


# The fixes, by rule: each returns an edit, its range and text, or a refusal.
FIXES: dict[str, Callable[[Site, int], tuple[int, int, bytes] | str]] = {
    "stray-closer": delete_closer, "bracket-in-string": string_to_if,
    "bracket-in-else": swap_else, "set-block-data": wrap_raw,
}


# The rules, tried in this order; the first that matches decides.
RULES: dict[str, Rule] = {
    "jinja-floor-division": Rule("not to rewrite: grammar gap", "note", "no",
                                 "Triage", jinja_floor_division),
    "dialect-escape": Rule("not benign", "note", "no", "Triage", dialect_escape),
    "statement": Rule("not to rewrite", "note", "no", "What to leave", statement),
    "grammar-gap": Rule("not to rewrite", "note", "no", "What to report",
                        grammar_gap),
    "fixture": Rule("not to rewrite", "note", "no", "What to leave", fixture),
    "set-block-data": Rule("benign, a workaround", "note",
                           "with --set-blocks, no Jinja in it", "Data in a set block",
                           set_block_data),
    "stray-closer": Rule("benign", "warning", "yes", "A stray closer", stray_closer),
    "bracket-in-string": Rule("benign when paired, else benign or bug", "warning",
                              "when paired", "A bracket in a string",
                              bracket_in_string),
    "bracket-in-else": Rule("benign when paired, else benign or bug", "warning",
                            "when paired, negating a `not` only",
                            "A bracket in an `else`", bracket_in_else),
    "unknown": Rule("none of the above", "warning", "no", "Triage", None),
}


def read(source: bytes, path: str, parsers: dict[str, tree_sitter.Parser],
         family: str) -> Site | None:
    """Return the site of SOURCE at PATH read with FAMILY, None when it is clean."""
    root = parsers[family].parse(source).root_node
    error = first_error(root)
    return None if error is None else Site(source, path, parsers, family, root)


def classify(site: Site) -> Finding:
    """Return the finding of the first rule that matches SITE, else unknown's."""
    found = (rule.match(site) for rule in RULES.values() if rule.match is not None)
    return next((f for f in found if f is not None),
                matched(site, "unknown", "no rule matches the first error"))


def examine(source: bytes, path: str, parsers: dict[str, tree_sitter.Parser],
            family: str) -> Finding | None:
    """Return the finding of SOURCE at PATH read with FAMILY, None when it is clean."""
    site = read(source, path, parsers, family)
    return None if site is None else classify(site)


def guard(site: Site, edited: bytes, end: int) -> bool:
    """Say whether an edit of SITE's file into EDITED, ending at END, is kept.

    A family that read the file clean still does; with the project's
    family, the first error, if any, starts at or after END.
    """
    after = {f: first_error(p.parse(edited).root_node) for f, p in site.parsers.items()}
    other = OTHER[site.family]
    broken = after[other] is not None and first_error(site.other) is None
    early = after[site.family] is not None and after[site.family].start_byte < end
    return not (broken or early)


def repair(source: bytes, path: str, parsers: dict[str, tree_sitter.Parser],
           family: str, *, set_blocks: bool
           ) -> tuple[bytes, list[tuple[tuple[int, int], Finding]]]:
    """Return SOURCE at PATH fixed, and a note per edit, with its place.

    At most MAX_EDITS edits, each at the first error, each kept only if the
    guard keeps it; set blocks are wrapped only with SET_BLOCKS. A note's
    place is the line and column of the edit's start, when it was made.
    """
    skipped = set() if set_blocks else {"set-block-data"}
    notes = []
    for _ in range(MAX_EDITS):
        site = read(source, path, parsers, family)
        finding = None if site is None else classify(site)
        if finding is None or finding.where < 0 or finding.rule in skipped:
            break
        edit = FIXES[finding.rule](site, finding.where)
        if isinstance(edit, str):
            break
        start, end, text = edit
        edited = source[:start] + text + source[end:]
        if not guard(site, edited, start + len(text)):
            break
        source = edited
        notes.append((position(source, start),
                      finding._replace(klass=FIXED, offset=start)))
    return source, notes


def report(path: str, place: tuple[int, int], finding: Finding) -> str:
    """Return the line printed for FINDING at PLACE in PATH, or for its fix."""
    rule = RULES[finding.rule]
    line, column = place
    if finding.klass == FIXED:
        return f"{path}:{line}:{column}: note: fixed: {finding.note} [{finding.rule}]"
    return (f'{path}:{line}:{column}: {rule.severity}: {finding.klass}: {finding.note};'
            f' see "{rule.section}" in {HOWTO} [{finding.rule}]')


def libraries(directory: Path | None) -> dict[str, tree_sitter.Parser]:
    """Return each family's parser, from DIRECTORY or the checkout's dist/VERSION/."""
    if directory is None:
        try:
            meta = json.loads((ROOT / "tree-sitter.json").read_text())["metadata"]
        except (OSError, ValueError, KeyError) as error:
            message = f"{ROOT / 'tree-sitter.json'}: no version: {error}"
            raise CommandError(message) from error
        directory = ROOT / "dist" / meta["version"]
    parsers = {}
    for family, name in LIBRARIES.items():
        library = directory / f"libtree-sitter-{name.replace('_', '-')}.so"
        try:
            loaded = ctypes.cdll.LoadLibrary(str(library))
            function = getattr(loaded, f"tree_sitter_{name}")
            function.restype = ctypes.c_void_p
            capsule = ctypes.pythonapi.PyCapsule_New
            capsule.restype = ctypes.py_object
            capsule.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
            language = tree_sitter.Language(
                capsule(function(), b"tree_sitter.Language", None))
        except (OSError, AttributeError, ValueError) as error:
            message = f"{library}: cannot load ({error}); run make dist"
            raise CommandError(message) from error
        parsers[family] = tree_sitter.Parser(language)
    return parsers


def walk(paths: list[Path], excludes: list[str]) -> list[Path]:
    """Return the files of PATHS: a file as given, a folder's .sql files.

    A folder is walked in order, SKIPPED left out; a path that matches a
    pattern of EXCLUDES, as fnmatch reads it, is left out.
    """
    found = []
    for path in paths:
        if path.is_dir():
            for folder, subfolders, names in os.walk(path):
                subfolders[:] = sorted(set(subfolders) - SKIPPED)
                found.extend(Path(folder, name) for name in sorted(names)
                             if name.endswith(".sql"))
        elif path.is_file():
            found.append(path)
        else:
            message = f"{path}: no such file or folder"
            raise CommandError(message)
    return [p for p in found
            if not any(fnmatch.fnmatch(p.as_posix(), g) for g in excludes)]


def within(path: Path) -> str:
    """Return PATH within its dbt project, else as given.

    From the nearest folder above it that holds a `dbt_project.yml`: the
    rules read `macros/` and `tests/` there, as dbt's default paths.
    """
    resolved = path.resolve()
    project = next((p for p in resolved.parents if (p / "dbt_project.yml").is_file()),
                   None)
    return (path if project is None else resolved.relative_to(project)).as_posix()


def run(options: argparse.Namespace, parsers: dict[str, tree_sitter.Parser]) -> int:
    """Check or fix each file of OPTIONS; return 1 if a line is a warning, else 0.

    `fix` writes its edits and prints a note per edit, then what `check`
    prints; with --diff, it prints a unified diff alone and writes nothing.
    """
    warned = False
    for path in walk(options.paths, options.exclude):
        try:
            before = path.read_bytes()
        except OSError as error:
            message = f"{path}: {error.strerror}"
            raise CommandError(message) from error
        inside = within(path)
        after, notes = repair(before, inside, parsers, options.family,
                              set_blocks=options.set_blocks) \
            if options.command == "fix" else (before, [])
        if options.diff:
            sys.stdout.writelines(difflib.unified_diff(
                before.decode(errors="surrogateescape").splitlines(keepends=True),
                after.decode(errors="surrogateescape").splitlines(keepends=True),
                str(path), str(path)))
            after, notes = before, []
        elif after != before:
            path.write_bytes(after)
        finding = examine(after, inside, parsers, options.family)
        shown = notes + ([(position(after, finding.offset), finding)]
                         if finding and not options.diff else [])
        sys.stdout.writelines(f"{report(str(path), *note)}\n" for note in shown)
        warned |= finding is not None and RULES[finding.rule].severity == "warning"
    return int(warned)


def main(argv: list[str] | None = None,
         parsers: dict[str, tree_sitter.Parser] | None = None) -> int:
    """Run the command line ARGV; PARSERS, if given, stand for the libraries."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--family", choices=LIBRARIES, default="standard")
    common.add_argument("--library-dir", type=Path)
    common.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    common.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    parser = argparse.ArgumentParser(prog="conform.py",
                                     description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", parents=[common]).set_defaults(
        set_blocks=False, diff=False)
    fix = commands.add_parser("fix", parents=[common])
    fix.add_argument("--set-blocks", action="store_true")
    fix.add_argument("--diff", action="store_true")
    commands.add_parser("rules")
    options = parser.parse_args(argv)
    if options.command == "rules":
        for name, rule in RULES.items():
            sys.stdout.write(f"{name}\t{rule.klass}\t{rule.severity}\t{rule.fix}\n")
        return 0
    if options.command == "fix" and any("dbt_packages" in p.parts
                                        for p in options.paths):
        parser.error("fix edits no file under dbt_packages/, which dbt deps rewrites")
    try:
        return run(options, parsers or libraries(options.library_dir))
    except CommandError as error:
        sys.stderr.write(f"conform.py: {error}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())

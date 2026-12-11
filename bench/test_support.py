# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""bench/support's units and reading, as plan 023 and the how-to define them.

Run: python3 -I -m unittest discover -s bench -p 'test_*.py'

With this repository's standard parser; tree-sitter-sql's reading is
checked where it is fetched, by the plan's acceptance script.
"""

import contextlib
import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import support
import tree_sitter
import trees

PARSER = tree_sitter.Parser(trees.language("standard"))
# The bound of a pass over a long blanked run: a regex that backtracks over
# it takes minutes (plan 023, the design critic), a linear one milliseconds.
SECONDS = 5


def read(source: bytes) -> dict[str, tuple[int, int]]:
    """Return what the standard parser reads of SOURCE's units, the else view too."""
    view, unshown = support.else_reading(source, PARSER)
    return support.read(support.units(source), PARSER.parse(source).root_node,
                        external=False, view=view, unshown=unshown)


def end_of(source: bytes, text: bytes, start: int = 0) -> int:
    """Return the offset just past TEXT's first occurrence from START in SOURCE."""
    return source.index(text, start) + len(text)


class Units(unittest.TestCase):
    """The units of decision 2, found whatever the grammar."""

    def test_blanks_jinja(self) -> None:
        """A `select` in `{{ }}`, a tag or a Jinja comment is no unit."""
        source = (b'select {{ "select" }} {# select #}\n'
                  b'{% set q = "select" %}\nselect 1\n')
        found = support.units(source)
        self.assertEqual(found.queries, [0, source.index(b"select 1")])
        self.assertEqual(found.ctes, [])

    def test_raw_body_kept(self) -> None:
        """`raw`'s tags are blanked, its body is text, as Jinja renders it."""
        source = b"{% raw %}select 1{% endraw %}\n"
        self.assertEqual(support.units(source).queries, [len(b"{% raw %}")])

    def test_macro_blocks(self) -> None:
        """`macro`, `test` and `materialization` blocks, nested ones each."""
        source = (b"{% macro a() %}{% macro b() %}x{% endmacro %}{% endmacro %}\n"
                  b"{% test t(model) %}y{% endtest %}\n"
                  b"{% materialization m, default %}z{% endmaterialization %}\n"
                  b"{# {% macro c() %}{% endmacro %} #}\n{{ macro }}\n")
        inner = source.index(b"{% macro b")
        outer_end = end_of(source, b"{% endmacro %}", end_of(source, b"{% endmacro %}"))
        want = [(0, outer_end), (inner, end_of(source, b"{% endmacro %}")),
                (source.index(b"{% test"), end_of(source, b"{% endtest %}")),
                (source.index(b"{% materialization"),
                 end_of(source, b"{% endmaterialization %}"))]
        self.assertEqual(sorted(support.units(source).macros), sorted(want))

    def test_crlf(self) -> None:
        """Jinja2 reads CR LF as LF; the units keep the file's offsets."""
        source = b"{% if a %}\r\nselect 1\r\n{% endif %}\r\n"
        found = support.units(source)
        self.assertEqual(found.queries, [source.index(b"select")])
        self.assertEqual(len(found.lines), 3)

    def test_lone_cr(self) -> None:
        """Jinja2 reads a lone CR as LF too."""
        source = b"{# c #}\rselect 1\r"
        self.assertEqual(support.units(source).queries, [source.index(b"select")])

    def test_multibyte_offsets(self) -> None:
        """Offsets count bytes, past multi-byte characters and CR LF alike."""
        source = ("-- é €\r\n{% macro m() %}\r\nselect 1\r\n{% endmacro %}\r\n"
                  "{# a\r\nb #}select 2\r\n").encode()
        found = support.units(source)
        self.assertEqual(found.macros, [(source.index(b"{% macro"),
                                         end_of(source, b"{% endmacro %}"))])
        self.assertEqual(found.queries, [source.index(b"select 1"),
                                         source.index(b"select 2")])

    def test_cte_places(self) -> None:
        """A name and `as (` after `with`, `with recursive`, a comma, a line start."""
        source = (b"with recursive r as (select 1),\nb as (select 2), c as (\n"
                  b"select 3\n), d as (select 4)\nselect 1\n")
        want = [source.index(n) for n in (b"r as", b"b as", b"c as", b"d as")]
        self.assertEqual(support.units(source).ctes, want)
        self.assertEqual(support.units(b"with recursive_x as (select 1) select 1").ctes,
                         [len(b"with ")])

    def test_long_blank_run(self) -> None:
        """A long blanked comment costs linear time, and hides nothing after it."""
        tail = b"#}\nwith q as (select 1) select * from q\n"
        source = b"{# " + b"a\n" * 50_000 + tail
        started = time.monotonic()
        found = support.units(source)
        self.assertLess(time.monotonic() - started, SECONDS)
        self.assertEqual(found.ctes, [source.index(b"q as")])


class Read(unittest.TestCase):
    """What a grammar reads, decision 3, with the standard parser."""

    def test_cte_in_error(self) -> None:
        """A `cte` node under an ERROR is not read; the same CTE alone is."""
        broken = b"with a as (select 1)) select * from a\n"
        self.assertEqual(read(broken)["ctes"], (0, 1))
        self.assertEqual(read(broken.replace(b"))", b")"))["ctes"], (1, 1))

    def test_select_in_comments(self) -> None:
        """A `select` in a SQL comment is a unit that no grammar reads."""
        source = b"{# select #}\n-- select\nselect 1\n"
        self.assertEqual(support.units(source).queries,
                         [source.index(b"select\n"), source.index(b"select 1")])
        self.assertEqual(read(source)["queries"], (1, 2))

    def test_line_with_loose(self) -> None:
        """A line of stray loose text is not read."""
        self.assertEqual(read(b"select 1;\nfoo bar\n")["lines"], (1, 2))

    def test_line_in_else(self) -> None:
        """A skipped `else` branch is read by the else view, its tag as a tag.

        The skipped branch runs from the `else` tag through the `endif` tag;
        the else view shows what follows the `else` tag.
        """
        result = read(b"{% if a %}\nselect 1\n{% else %}\nselect 2\n{% endif %}\n")
        self.assertEqual(result["lines"], (5, 5))
        self.assertEqual(result["queries"], (2, 2))

    def test_elif_unread(self) -> None:
        """An `elif` branch, which neither reading shows, is not read."""
        source = (b"{% if a %}\nselect 1\n{% elif b %}\nselect 2\n{% else %}\n"
                  b"select 3\n{% endif %}\n")
        result = read(source)
        self.assertEqual(result["lines"], (5, 7))
        self.assertEqual(result["queries"], (2, 3))

    def test_cte_in_else(self) -> None:
        """A CTE in an `else` branch is read by the else view's parse."""
        source = (b"{% if a %}\nselect 1\n{% else %}\n"
                  b"with q as (select 2) select * from q\n{% endif %}\n")
        self.assertEqual(read(source)["ctes"], (1, 1))

    def test_missing_at_line_end(self) -> None:
        """A MISSING node at a line's end, of no width, touches that line."""
        self.assertEqual(read(b"select 1 from t where a in (1, 2\n")["lines"], (0, 1))

    def test_gap_inside_error(self) -> None:
        """A line inside a wide ERROR is not read, past a smaller gap within it."""
        self.assertEqual(read(b"select (1\nselect 2\n")["lines"], (0, 2))

    def test_cells(self) -> None:
        """A cell is `N (P%)`, `N of M (P%)` where its total is not Count's."""
        files = {"tree-sitter-sql": (41, 2616), "plain": (865, 2616),
                 "as is": (2602, 2616), "`fix`": (2604, 2616),
                 "`fix --set-blocks`": (2605, 2616)}
        ctes = dict.fromkeys(files, (1739, 1827)) | {"`fix`": (1742, 1829)}
        columns = {c: {"files": files[c], "lines": (1, 1), "macros": (1, 1),
                       "ctes": ctes[c], "queries": (1, 1)} for c in files}
        rows = support.table(columns).splitlines()
        self.assertEqual(len({len(row) for row in rows}), 1, "columns padded")
        self.assertIn("| 2,604 (99.5%) ", rows[2])
        self.assertIn("| 1,742 of 1,829 (95.2%) ", rows[5])
        self.assertEqual([c.strip() for c in rows[0].strip("|").split("|")],
                         ["Unit", "Count", *files])



def fake_measure(name: str, _folder: Path, _sql: Path) -> dict:
    """Return counts for every family and column of the set NAME, the same each time."""
    present = 100 if name == "corpus" else 40
    return {(family, column): {unit: [present - i - j, present]
                               for j, unit in enumerate(support.ROWS)}
            for family in support.FAMILIES
            for i, column in enumerate(support.COLUMNS)}


def run_main(*arguments: str) -> tuple[int, str, str]:
    """Run bench/support's main on fake counts: its status, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with (mock.patch.object(support, "measure", fake_measure),
          mock.patch.object(support.trees, "language"),
          mock.patch("sys.argv", ["support", "c", "h", "s", *arguments]),
          contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
        status = support.main()
    return status, out.getvalue(), err.getvalue()


class Check(unittest.TestCase):
    """--check: a file must hold every heading and table as printed."""

    def test_check_passes(self) -> None:
        """A file that holds the four tables among other text passes, silently."""
        _, tables, _ = run_main()
        with tempfile.TemporaryDirectory() as scratch:
            figures = Path(scratch) / "figures.md"
            figures.write_text(f"# Figures\n\nSome prose.\n\n{tables}More prose.\n")
            status, out, err = run_main("--check", str(figures))
        self.assertEqual((status, out, err), (0, tables, ""))

    def test_check_names_the_file(self) -> None:
        """A figure changed in the first and the last table: both, and only they, named.

        A set's two families have the same counts, so the last table's figure
        is changed at its last occurrence.
        """
        _, tables, _ = run_main()
        changed = tables.replace("| 99 (99.0%)", "| 98 (99.0%)", 1)
        self.assertIn("| 39 (97.5%)", tables)
        before, _, after = changed.rpartition("| 39 (97.5%)")
        changed = f"{before}| 38 (97.5%){after}"
        with tempfile.TemporaryDirectory() as scratch:
            good, bad = Path(scratch) / "good.md", Path(scratch) / "bad.md"
            good.write_text(tables)
            bad.write_text(changed)
            status, _, err = run_main("--check", str(good), str(bad))
        self.assertEqual(status, 1)
        self.assertIn(str(bad), err)
        self.assertNotIn(str(good), err)
        headings = [line for line in tables.splitlines() if line.startswith("### ")]
        named = [heading for heading in headings if heading in err]
        self.assertEqual(named, ["### Tuned, standard family",
                                 "### Held out, Snowflake family"])


if __name__ == "__main__":
    unittest.main()

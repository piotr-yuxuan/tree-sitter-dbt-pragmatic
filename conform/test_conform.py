# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""conform.py, as plan 022 and docs/reference/conform.md specify it.

Run: python3 -I -m unittest discover -s conform

The languages come from the generated parsers, through bench/trees.py, so
that no `make dist` is needed.
"""

import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

import tree_sitter

import conform

sys.path.insert(0, str(conform.ROOT / "bench"))
import trees

PARSERS = {family: tree_sitter.Parser(trees.language(family))
           for family in conform.LIBRARIES}
# The format of a line, decision 5 of plan 022.
LINE = re.compile(r"^[^:]+:[0-9]+:[0-9]+: (warning|note): .+ \[[a-z-]+\]$")
STRAY = "{% macro a() %}select 1{% endmacro %}}\n"


def run(*argv: str) -> tuple[int, str]:
    """Return the exit status and the output of the command line ARGV."""
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        status = conform.main(list(argv), PARSERS)
    return status, output.getvalue()


class Skeleton(unittest.TestCase):
    """The command line, the walk, the first error, the format, the exits."""

    def setUp(self) -> None:
        """Make a scratch project."""
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def write(self, name: str, text: str) -> Path:
        """Write TEXT to NAME under the scratch project; return its path."""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_format_two_findings(self) -> None:
        """Each failing file gives one line in the GNU format, in order."""
        self.write("macros/a.sql", STRAY)
        self.write("macros/b.sql", STRAY)
        self.write("models/clean.sql", "select 1\n")
        status, output = run("check", str(self.root))
        lines = output.splitlines()
        self.assertEqual(status, 1)
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertRegex(line, LINE)
        self.assertTrue(lines[0].startswith(f"{self.root}/macros/a.sql:1:38: "))
        self.assertTrue(lines[1].startswith(f"{self.root}/macros/b.sql:1:38: "))

    def test_column_in_characters(self) -> None:
        """A U+00A0 before the error counts one column, not two bytes."""
        path = self.write("macros/a.sql",
                          "{% macro a() %}select '\u00a0'{% endmacro %}}\n")
        _, output = run("check", str(path))
        self.assertTrue(output.startswith(f"{path}:1:40: "), output)

    def test_exit_clean(self) -> None:
        """A clean file: exit 0, nothing printed."""
        self.write("models/clean.sql", "select 1\n")
        self.assertEqual(run("check", str(self.root)), (0, ""))

    def test_exit_warning(self) -> None:
        """A warning: exit 1."""
        self.write("macros/a.sql", STRAY)
        self.assertEqual(run("check", str(self.root))[0], 1)

    def test_exit_missing_library(self) -> None:
        """No library: exit 2, saying to run make dist on standard error."""
        self.write("models/clean.sql", "select 1\n")
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            status = conform.main(["check", "--library-dir", str(self.root / "none"),
                                   str(self.root)])
        self.assertEqual(status, 2)
        self.assertIn("make dist", error.getvalue())

    def test_exit_usage(self) -> None:
        """A usage error, no path: exit 2."""
        with (contextlib.redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit) as caught):
            conform.main(["check"], PARSERS)
        self.assertEqual(caught.exception.code, 2)

    def test_exit_missing_path(self) -> None:
        """A path that does not exist: exit 2."""
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run("check", str(self.root / "none"))[0], 2)

    def test_walk(self) -> None:
        """A folder gives its .sql files in order, dbt's own folders left out."""
        for name in ["models/b.sql", "models/a.sql", "macros/m.sql", "target/t.sql",
                     "dbt_packages/p/x.sql", "logs/l.sql", ".git/g.sql",
                     "models/deep/target/t.sql", "models/notes.md"]:
            self.write(name, "select 1\n")
        found = [p.relative_to(self.root).as_posix()
                 for p in conform.walk([self.root], [])]
        self.assertEqual(found, ["macros/m.sql", "models/a.sql", "models/b.sql"])

    def test_walk_file_as_given(self) -> None:
        """A file named on the command line is read, whatever its folder."""
        path = self.write("target/t.sql", "select 1\n")
        self.assertEqual(conform.walk([path], []), [path])

    def test_exclude(self) -> None:
        """--exclude leaves out the paths its pattern matches."""
        self.write("models/a.sql", STRAY)
        self.write("integration_tests/b.sql", STRAY)
        status, output = run("check", "--exclude", "*/integration_tests/*",
                             str(self.root))
        self.assertEqual(status, 1)
        self.assertEqual([line.split(":")[0] for line in output.splitlines()],
                         [f"{self.root}/models/a.sql"])

    def test_rules_lines(self) -> None:
        """`rules` prints a line per rule: id, class, severity, fix."""
        status, output = run("rules")
        self.assertEqual(status, 0)
        for line in output.splitlines():
            fields = line.split("\t")
            self.assertEqual(len(fields), 4, line)
            self.assertIn(fields[2], {"note", "warning"})


if __name__ == "__main__":
    unittest.main()

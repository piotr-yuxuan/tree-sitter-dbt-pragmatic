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


# The how-to's examples, as the probe wrote them in its synthetic inputs.
FLOOR = "{% macro m(n) %}{% set half = n // 2 %}select {{ half }} as h{% endmacro %}\n"
ESCAPE = ("{% macro m() %}select * from t where a like 'x%' escape '\\'"
          "{% endmacro %}\n")
GRANT = """{% macro grant_it(relation) %}
grant select on all tables in schema {{ relation.schema }} to role reporter;
{% endmacro %}
"""
FIXTURE = """{% set actual = my_pkg.generate_sql('orders') %}
{% set expected %}
select * from 'raw'.'orders'
{% endset %}
{{ assert_equal(actual | trim, expected | trim) }}
"""
PROSE = """{% macro w() %}
{% set msg %}
The macro cannot be used with ephemeral models, as it relies on the information schema.
{% endset %}
{% do log(msg) %}
{% endmacro %}
"""
STRING = """{{ 'with unioned as (' if sources | length > 1 }}
select id from a
{% if sources | length > 1 %}) select * from unioned{% endif %}
"""
STRING_UNPAIRED = """{{ 'with unioned as (' if var('many') }}
select id from a
{% if var('several') %}) select * from unioned{% endif %}
"""
ELSE = """{% for c in columns %}
  {% if loop.first %}with checks as ({% endif %}
  select '{{ c }}' as column_name
  {% if not loop.last %}union all{% else %}) select * from checks{% endif %}
{% endfor %}
"""
ELSE_UNPAIRED = """select * from (
{% if not var('x') %}select 1 as a{% else %}select 2 as a) w{% endif %}
"""


def found(text: str, path: str = "models/m.sql",
          family: str = "standard") -> conform.Finding | None:
    """Return the finding of TEXT at PATH, read with FAMILY."""
    return conform.examine(text.encode(), path, PARSERS, family)


def rule_of(text: str, path: str = "models/m.sql", family: str = "standard") -> str:
    """Return the rule of TEXT's finding at PATH with FAMILY, or "clean"."""
    finding = found(text, path, family)
    return finding.rule if finding else "clean"


class Rules(unittest.TestCase):
    """Each rule on an example of the how-to that it matches, and a near miss."""

    def test_rules_table(self) -> None:
        """The ten rules of decision 3, in order, with their severities."""
        _, output = run("rules")
        rows = [line.split("\t") for line in output.splitlines()]
        self.assertEqual([(r[0], r[2]) for r in rows], [
            ("jinja-floor-division", "note"), ("dialect-escape", "note"),
            ("statement", "note"), ("grammar-gap", "note"), ("fixture", "note"),
            ("set-block-data", "note"), ("stray-closer", "warning"),
            ("bracket-in-string", "warning"), ("bracket-in-else", "warning"),
            ("unknown", "warning")])

    def test_rule_jinja_floor_division(self) -> None:
        """Jinja's `//`, a comment to Snowflake's family; standard reads it."""
        self.assertEqual(rule_of(FLOOR, "macros/m.sql", "snowflake"),
                         "jinja-floor-division")
        self.assertEqual(rule_of("{% macro m(n) %}select {{ n // 60 }} as minutes"
                                 " from t{% endmacro %}\n", "macros/m.sql",
                                 "snowflake"), "jinja-floor-division")
        self.assertEqual(rule_of(FLOOR, "macros/m.sql", "standard"), "clean")

    def test_rule_dialect_escape(self) -> None:
        """A backslash in a string: an escape to Snowflake's family only."""
        self.assertEqual(rule_of(ESCAPE, "macros/m.sql", "snowflake"), "dialect-escape")
        self.assertEqual(rule_of(ESCAPE, "macros/m.sql", "standard"), "clean")
        # The other way round, a standard project read as standard: no
        # dialect rule hides a file that Snowflake's family would read.
        self.assertEqual(rule_of("select 'a\\'b' as c from t\n"), "unknown")

    def test_rule_statement(self) -> None:
        """A statement other than a query: a `grant`; a query with a typo is not."""
        self.assertEqual(rule_of(GRANT, "macros/g.sql"), "statement")
        self.assertEqual(rule_of(GRANT, "macros/g.sql", "snowflake"), "statement")
        self.assertNotEqual(rule_of("select a,, b from t\n"), "statement")

    def test_rule_grammar_gap(self) -> None:
        """Valid SQL the grammar lacks; a doubled `and` is no gap."""
        fetch = "select id from {{ ref('a') }} order by id fetch first 10 rows only\n"
        top = "select top (10) coalesce(a, b) as c from {{ ref('a') }}\n"
        for text in [fetch, top]:
            self.assertEqual(rule_of(text), "grammar-gap", text)
        self.assertEqual(rule_of("select * from t where a = {{ var('x') }} and and"
                                 " b = 1\n"), "unknown")

    def test_rule_fixture(self) -> None:
        """An asserted set block of SQL in a test; the same text in a model is not."""
        self.assertEqual(rule_of(FIXTURE, "tests/test_generated.sql"), "fixture")
        self.assertNotEqual(rule_of(FIXTURE, "models/generated.sql"), "fixture")

    def test_rule_set_block_data(self) -> None:
        """Prose in a set block; a set block of SQL with a typo is not data."""
        self.assertEqual(rule_of(PROSE, "macros/w.sql"), "set-block-data")
        self.assertEqual(rule_of("{% macro cols() %}{% set cols %}a, b) c{% endset %}"
                                 "{{ return(cols) }}{% endmacro %}\n", "macros/c.sql"),
                         "unknown")

    def test_rule_stray_closer(self) -> None:
        """A `}` or `%}` after a tag outside any macro; in a model it renders."""
        finding = found(STRAY, "macros/a.sql")
        self.assertEqual((finding.rule, finding.where), ("stray-closer", 37))
        percent = ("{#- Counts -#}\n\n{% macro row_count(relation) %}select count(*)"
                   " from {{ relation }}{% endmacro %}\n\n{#- Sizes -#}%}\n\n"
                   "{% macro size(relation) %}select sum(bytes) from {{ relation }}"
                   "{% endmacro %}\n")
        self.assertEqual(rule_of(percent, "macros/r.sql"), "stray-closer")
        self.assertEqual(rule_of("select {{ ref('a') }}} as x\n"), "unknown")

    def test_rule_bracket_in_string(self) -> None:
        """A `(` in `{{ '… (' if c }}`, its `)` under the same condition."""
        finding = found(STRING)
        self.assertEqual((finding.rule, finding.klass, finding.where),
                         ("bracket-in-string", "benign", 0))
        close = """{% for t in tables %}
{% if loop.first %}select * from ({% endif %}
select id from {{ t }}
{{ 'union all' if not loop.last else ') u' }}
{% endfor %}
"""
        self.assertEqual(found(close)[:2], ("bracket-in-string", "benign"))
        self.assertEqual(rule_of("select * from (select 1 as a\n"), "unknown")

    def test_rule_bracket_in_else(self) -> None:
        """A `)` in an `else` branch, which the parser skips."""
        finding = found(ELSE)
        self.assertEqual(finding[:2], ("bracket-in-else", "benign"))
        self.assertEqual(finding.where, ELSE.index("{% if not loop.last"))
        wrap = """select * from {% if var('wrap') %}({% endif %}
  select 1 as a
{% if not var('wrap') %} {% else %}) w{% endif %}
"""
        self.assertEqual(found(wrap)[:2], ("bracket-in-else", "benign"))
        self.assertEqual(rule_of("select * from (\n{% if not var('x') %}select 1 as a"
                                 "{% else %}select 2 as a{% endif %}\n"), "unknown")

    def test_bracket_paired_and_not(self) -> None:
        """A bracket whose other side stands under another condition: benign or bug."""
        self.assertEqual(found(STRING_UNPAIRED)[:2],
                         ("bracket-in-string", "benign or bug"))
        self.assertEqual(found(ELSE_UNPAIRED)[:2], ("bracket-in-else", "benign or bug"))

    def test_rule_unknown(self) -> None:
        """No rule: unknown, at the first error; a kind the plan cut is unknown."""
        text = "select * from {{ ref('payments') }}\n{{ live_only() }}\nand not d\n"
        finding = found(text)
        self.assertEqual(finding.rule, "unknown")
        error = conform.first_error(PARSERS["standard"].parse(text.encode()).root_node)
        self.assertEqual(finding.offset, error.start_byte)

    def test_join_two_expressions_on_a_line(self) -> None:
        """Beside a `{{ config() }}` or another conditional, the string is found."""
        for head in ["{{ config(materialized='view') }} ", "{{ 'x' if many }} "]:
            text = head + STRING.replace("sources | length > 1", "many")
            finding = found(text)
            self.assertEqual((finding.rule, finding.klass, finding.where),
                             ("bracket-in-string", "benign", len(head)), head)


if __name__ == "__main__":
    unittest.main()

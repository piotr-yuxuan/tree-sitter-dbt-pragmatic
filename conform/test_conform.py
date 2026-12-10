# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""conform.py, as plan 022 and docs/reference/conform.md specify it.

Run: python3 -I -m unittest discover -s conform

The languages come from the generated parsers, through bench/trees.py, so
that no `make dist` is needed.
"""

import contextlib
import io
import itertools
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import jinja2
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

    def test_within(self) -> None:
        """A file's path within its project starts at its dbt_project.yml."""
        self.write("work/macros/shop/dbt_project.yml", "name: shop\n")
        path = self.write("work/macros/shop/models/m.sql", STRAY)
        self.assertEqual(conform.within(path), "models/m.sql")
        self.assertEqual(conform.within(Path("macros/a.sql")), "macros/a.sql")
        status, _ = run("fix", str(self.root))
        self.assertEqual((status, path.read_text()), (1, STRAY))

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
        # A `macros` folder elsewhere than at the project's root, and a `}`
        # inside a macro, which renders: no stray closer.
        self.assertEqual(rule_of(STRAY, "models/macros/a.sql"), "unknown")
        inside = "{% macro a() %}select 1 }{% endmacro %}\n"
        self.assertNotEqual(rule_of(inside, "macros/a.sql"), "stray-closer")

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

    def test_bracket_under_an_unpaired_if(self) -> None:
        """An `if` that Jinja2's tree and the tags do not pair is no condition known.

        Jinja2 gives `{%` then a new line then `if` the line of `if`, the
        tags that of `{%`; the `)` renders under `a` and `b`, the `(` under
        `a` alone.
        """
        text = """{% if a %}
{{ 'with u as (' if a }}
select 1
{%
  if b %}) select 2{% endif %}
{% endif %}
"""
        finding = found(text)
        self.assertEqual(finding.rule, "bracket-in-string")
        self.assertNotEqual(finding.klass, "benign")

    def test_bracket_under_an_outer_if(self) -> None:
        """An `if` around one side only, paired or not, makes the sides differ."""
        for opening in ["{% if u %}", "{%\n  if u %}"]:
            text = opening + """{{ 'with x as (' if a }}{% endif %}
select 1
{% if a %}) select 2{% endif %}
"""
            finding = found(text)
            self.assertEqual((finding.rule, finding.klass),
                             ("bracket-in-string", "benign or bug"), opening)
            self.assertEqual(fixed(text), text, opening)

    def test_loop_ends_need_a_loop(self) -> None:
        """`loop.first` and `loop.last` pair a bracket inside a `for` only."""
        text = """{{ 'with x as (' if loop.first }}select 1
{% if loop.last %}) select 2{% endif %}
"""
        looped = "{% for t in ts %}" + text + "{% endfor %}\n"
        self.assertEqual(found(looped)[:2], ("bracket-in-string", "benign"))
        self.assertEqual(found(text)[:2], ("bracket-in-string", "benign or bug"))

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


# dbt's Jinja, enough to render the cases: its two extensions, no escaping.
RENDER = jinja2.Environment(extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols"],
                            keep_trailing_newline=True,
                            autoescape=jinja2.select_autoescape(default_for_string=False))
MARKS = """select 0 as z
{{- ' with u as (' if many -}}
  select id from a
{%- if many %}) select * from u{% endif %}
"""
CLOSE = """{% for t in tables %}
{% if loop.first %}select * from ({% endif %}
select id from {{ t }}
{{ 'union all' if not loop.last else ') u' }}
{% endfor %}
"""
ELSE_MARKS = """{% for c in columns %}
  {%- if loop.first %}with checks as ({% endif -%}
  select '{{ c }}' as column_name
  {%- if not loop.last -%}
    union all
  {%- else +%}
    ) select * from checks
  {%+ endif %}
{% endfor %}
"""
ESCAPED = """{% if many %}with u as ({% endif %}
select id from a
{{ ")\\n select * from u" if many }}
"""


def fixed(text: str, path: str = "models/m.sql", *, set_blocks: bool = False) -> str:
    """Return TEXT at PATH as `fix` leaves it, with the standard family."""
    out, _ = conform.repair(text.encode(), path, PARSERS, "standard",
                            set_blocks=set_blocks)
    return out.decode()


def combinations(**values: list) -> list[dict]:
    """Return every combination of VALUES, a list of values per name."""
    return [dict(zip(values, chosen, strict=True))
            for chosen in itertools.product(*values.values())]


class Fixes(unittest.TestCase):
    """Each fix: its exact text, a clean parse, the same render (decision 6)."""

    def check_fixed(self, before: str, after: str, contexts: list[dict],
                    path: str = "models/m.sql", *, set_blocks: bool = False) -> None:
        """Assert that fixing BEFORE gives AFTER, clean, rendering the same."""
        self.assertEqual(fixed(before, path, set_blocks=set_blocks), after)
        for family, parser in PARSERS.items():
            self.assertIsNone(conform.first_error(parser.parse(after.encode()).root_node),
                              family)
        for context in contexts:
            self.assertEqual(RENDER.from_string(after).render(context),
                             RENDER.from_string(before).render(context), context)

    def test_fix_stray_closer(self) -> None:
        """The stray `}` or `%}` is deleted; the macros render the same.

        dbt renders a macro file's macros, never its top level.
        """
        self.check_fixed(STRAY, "{% macro a() %}select 1{% endmacro %}\n", [],
                         "macros/a.sql")
        before = ("{% macro a() %}select 1{% endmacro %}\n{#- b -#}%}\n"
                  "{% macro b() %}select 2{% endmacro %}\n")
        after = fixed(before, "macros/a.sql")
        self.assertEqual(after, before.replace("%}\n{% macro b", "\n{% macro b"))
        self.assertIsNone(conform.examine(after.encode(), "macros/a.sql", PARSERS,
                                          "standard"))
        for name in ["a", "b"]:
            self.assertEqual(getattr(RENDER.from_string(after).module, name)(),
                             getattr(RENDER.from_string(before).module, name)())

    def test_fix_bracket_in_string(self) -> None:
        """`{{ 'a (' if c }}` becomes `{% if c %}a ({% endif %}`, marks outside."""
        self.check_fixed(STRING, STRING.replace(
            "{{ 'with unioned as (' if sources | length > 1 }}",
            "{% if sources | length > 1 %}with unioned as ({% endif %}"),
            combinations(sources=[["a"], ["a", "b"]]))
        self.check_fixed(MARKS, MARKS.replace(
            "{{- ' with u as (' if many -}}", "{%- if many %} with u as ({% endif -%}"),
            combinations(many=[False, True]))

    def test_fix_bracket_in_string_else_value(self) -> None:
        """The bracket in the `else` value goes first, the `not` removed."""
        self.check_fixed(CLOSE, CLOSE.replace(
            "{{ 'union all' if not loop.last else ') u' }}",
            "{% if loop.last %}) u{% else %}union all{% endif %}"),
            combinations(tables=[["a"], ["a", "b", "c"]]))

    def test_fix_escaped_string(self) -> None:
        """A value's escape is written decoded: Jinja2 decodes it in `{{ }}` only."""
        self.check_fixed(ESCAPED, ESCAPED.replace(
            '{{ ")\\n select * from u" if many }}',
            "{% if many %})\n select * from u{% endif %}"),
            combinations(many=[False, True]))

    def test_fix_bracket_in_else(self) -> None:
        """`{% if not c %}A{% else %}B{% endif %}` becomes `{% if c %}B{% else %}A`."""
        self.check_fixed(ELSE, ELSE.replace(
            "{% if not loop.last %}union all{% else %}) select * from checks"
            "{% endif %}",
            "{% if loop.last %}) select * from checks{% else %}union all{% endif %}"),
            combinations(columns=[["a"], ["a", "b", "c"]]))
        self.check_fixed(ELSE_MARKS, ELSE_MARKS.replace(
            "{%- if not loop.last -%}\n    union all\n  {%- else +%}\n"
            "    ) select * from checks\n  {%+ endif %}",
            "{%- if loop.last +%}\n    ) select * from checks\n  {%+ else -%}\n"
            "    union all\n  {%- endif %}"),
            combinations(columns=[["a"], ["a", "b", "c"]]))

    def test_fix_set_block_data(self) -> None:
        """With --set-blocks, a body of text is wrapped in `raw`, white space out."""
        self.assertEqual(fixed(PROSE, "macros/w.sql"), PROSE)
        after = PROSE.replace("{% set msg %}\nThe", "{% set msg %}\n{% raw %}The") \
            .replace("schema.\n{% endset %}", "schema.{% endraw %}\n{% endset %}")
        self.assertEqual(fixed(PROSE, "macros/w.sql", set_blocks=True), after)
        logged: list[str] = []
        for text in [PROSE, after]:
            RENDER.from_string(text, globals={"log": logged.append}).module.w()
        self.assertEqual(logged[0], logged[1])
        jinja = PROSE.replace("The macro", "The {{ m }} macro")
        self.assertEqual(fixed(jinja, "macros/w.sql", set_blocks=True), jinja)

    def test_fix_left_alone(self) -> None:
        """An unpaired bracket, and a value holding a Jinja delimiter, stay."""
        for text in [STRING_UNPAIRED, ELSE_UNPAIRED,
                     STRING.replace("'with unioned as ('", "'with {{ u }} as ('")]:
            self.assertEqual(fixed(text), text)

    def test_fix_not_a_or_b(self) -> None:
        """`not a or b` is `Or(Not(a), b)`: removing the word would change it."""
        text = ELSE.replace("if not loop.last", "if not loop.last or x")
        site = conform.read(text.encode(), "models/m.sql", PARSERS, "standard")
        where = text.index("{% if not loop.last or x")
        self.assertIsInstance(conform.swap_else(site, where), str)

    def test_fix_guard(self) -> None:
        """An edit is undone if an error stays before its end, or a family breaks."""
        text = "select 'a\\'b' as c from t\n"
        site = conform.read(text.encode(), "models/m.sql", PARSERS, "standard")
        self.assertFalse(conform.guard(site, text.encode(), len(text)))
        self.assertFalse(conform.guard(site, b"select 'a\\' as c from t\n", 0))
        self.assertTrue(conform.guard(site, b"select 'ab' as c from t\n", 0))

    def test_fix_guard_in_repair(self) -> None:
        """An edit that the guard refuses is undone: no edit, no note."""
        with mock.patch.object(conform, "guard", return_value=False):
            self.assertEqual(conform.repair(STRAY.encode(), "macros/a.sql", PARSERS,
                                            "standard", set_blocks=True),
                             (STRAY.encode(), []))

    def test_fix_stray_inside_a_macro(self) -> None:
        """A `}` inside a macro renders: it is never deleted."""
        inside = "{% macro a() %}select 1 }{% endmacro %}\n"
        for text, path in [(inside, "macros/a.sql"), (STRAY, "models/macros/a.sql")]:
            self.assertEqual(fixed(text, path), text)

    def test_fix_dbt_packages_refused(self) -> None:
        """`fix` refuses a path under dbt_packages/: exit 2, nothing written."""
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch, "dbt_packages", "p", "macros", "a.sql")
            path.parent.mkdir(parents=True)
            path.write_text(STRAY)
            with (contextlib.redirect_stderr(io.StringIO()),
                  self.assertRaises(SystemExit) as caught):
                conform.main(["fix", str(path)], PARSERS)
            self.assertEqual(caught.exception.code, 2)
            self.assertEqual(path.read_text(), STRAY)

    def test_fix_output(self) -> None:
        """`fix` prints a note per edit and exits as `check` would after it."""
        with tempfile.TemporaryDirectory() as scratch:
            Path(scratch, "dbt_project.yml").write_text("name: p\n")
            path = Path(scratch, "macros", "a.sql")
            path.parent.mkdir()
            path.write_text(STRAY)
            status, output = run("fix", str(path))
            self.assertEqual(status, 0)
            self.assertRegex(output, LINE)
            self.assertIn(f"{path}:1:38: note: fixed: ", output)
            self.assertEqual(run("check", str(path)), (0, ""))

    def test_fix_diff(self) -> None:
        """`fix --diff` prints the diff alone, writes nothing, exits as `check`."""
        with tempfile.TemporaryDirectory() as scratch:
            Path(scratch, "dbt_project.yml").write_text("name: p\n")
            path = Path(scratch, "macros", "a.sql")
            path.parent.mkdir()
            path.write_text(STRAY)
            status, output = run("fix", "--diff", str(path))
            self.assertEqual(status, 1)
            self.assertIn("-{% macro a() %}select 1{% endmacro %}}\n", output)
            self.assertIn("+{% macro a() %}select 1{% endmacro %}\n", output)
            self.assertNotIn(": warning: ", output)
            self.assertEqual(path.read_text(), STRAY)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Check ast-grep with each parser of dist/: its patterns and their matches.

Run after `make dist`; exits non-zero, printing the difference, when:
- a pattern of patterns.yml matches otherwise, on test/fixtures/, than it
  expects, with a Jinja parser;
- `{{ source($A, $B) }}` matches in with_else.sql's `else` branch, which the
  parser skips, or does not match there in its blanked else view;
- a plain parser finds other casts in test/fixtures/compiled/;
- a rule block of docs/how-to/use-from-an-agent.md matches otherwise, on
  recipes/, than recipes.tsv expects, a fix's replacement included, with a
  Jinja parser; or the page's rule blocks and recipes.tsv's rows name
  different rules.
ast-grep takes a custom language's name as a file type, which must be
letters and digits: `dbtpragmatic` names `dbt_pragmatic`.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FIXTURES = ROOT / "test" / "fixtures"
COMPILED = FIXTURES / "compiled"
ELSE = HERE / "with_else.sql"
GUIDE = ROOT / "docs" / "how-to" / "use-from-an-agent.md"
RECIPES = HERE / "recipes"
# Folder, C symbol of the language, name for ast-grep, whether it reads Jinja.
PARSERS = [
    ("standard", "tree_sitter_dbt_pragmatic", "dbtpragmatic", True),
    ("snowflake", "tree_sitter_dbt_pragmatic_snowflake", "dbtpragmaticsnowflake", True),
    ("plain", "tree_sitter_dbt_pragmatic_plain", "dbtpragmaticplain", False),
    ("snowflake-plain", "tree_sitter_dbt_pragmatic_snowflake_plain",
     "dbtpragmaticsnowflakeplain", False),
]
SOURCE = ("id: else-source\nlanguage: dbtpragmatic\nrule:\n"
          "  pattern: \"{{ source($A, $B) }}\"\n")
CAST = "id: plain-cast\nlanguage: dbtpragmatic\nrule:\n  kind: cast_expression\n"
ID = re.compile(r"^id: ([\w-]+)$", re.MULTILINE)
ENABLED_BY = re.compile(r"^  enabled_by: (heads|statement)$", re.MULTILINE)
EXPECT = re.compile(r"^    - ([\w/.-]+:\d+)$", re.MULTILINE)
# A block of YAML in the guide, unindented; a rule block holds `rule:`.
BLOCK = re.compile(r"^```yaml\n(.*?)^```$", re.MULTILINE | re.DOTALL)
RULE = re.compile(r"^rule:", re.MULTILINE)


def patterns() -> list[tuple[str, str | None, set[str], str]]:
    """Return patterns.yml's documents: id, feature needed, matches, text."""
    found = []
    for document in (HERE / "patterns.yml").read_text().split("\n---\n"):
        ids = ID.findall(document)
        if len(ids) != 1 or "language: dbtpragmatic\n" not in document:
            message = f"patterns.yml: a document without one id or its language: {ids}"
            raise SystemExit(message)
        feature = ENABLED_BY.search(document)
        found.append((ids[0], feature and feature[1], set(EXPECT.findall(document)),
                      document))
    return found


def recipes() -> tuple[str, dict[str, set[str]]]:
    """Return the guide's rule blocks, joined, and recipes.tsv's matches per rule.

    A rule block starts with `id: NAME`. recipes.tsv, after its header, has
    rows `NAME<TAB>path:line`, a fix's replacement after another tab, or
    `NAME<TAB>-` for no match; every rule has a row, every row a rule, and
    no two blocks share a name.
    """
    rules = [block for block in BLOCK.findall(GUIDE.read_text()) if RULE.search(block)]
    names = [rule.partition("\n")[0].removeprefix("id: ") for rule in rules]
    table = (HERE / "recipes.tsv").read_text().splitlines()[1:]
    rows = [row.split("\t", 1) for row in table]
    differ = sorted(set(names) ^ {rule for rule, _ in rows})
    twice = sorted(Counter(names) - Counter(set(names)))
    if differ or twice:
        message = ("use-from-an-agent.md's rule blocks, by their first line "
                   f"`id: NAME`, and recipes.tsv's rows differ: {differ}; "
                   f"names of more than one block: {twice}")
        raise SystemExit(message)
    expected: dict[str, set[str]] = {name: set() for name in names}
    for rule, match in rows:
        expected[rule] |= {match} - {"-"}
    return "\n---\n".join(rules), expected


def features(folder: str) -> set[str]:
    """Return the features of the parser of FOLDER that patterns may need."""
    have = set()
    if re.search(r"heads: *true", (ROOT / folder / "grammar.js").read_text()):
        have.add("heads")
    if '"type": "statement"' in (ROOT / folder / "src" / "node-types.json").read_text():
        have.add("statement")
    return have


def scan(work: Path, rules: str, target: Path) -> dict[str, set[str]]:
    """Return, per rule's id, the `path:line` that RULES match under TARGET."""
    (work / "rules.yml").write_text(rules)
    command = [shutil.which("ast-grep") or "ast-grep", "scan", "--custom-languages",
               "allow", "-c", "sgconfig.yml", "--rule", "rules.yml", "--json=compact",
               str(target)]
    out = subprocess.run(command, cwd=work, capture_output=True, text=True,
                         check=True, timeout=120)
    base = target if target.is_dir() else target.parent
    matches: dict[str, set[str]] = {}
    for match in json.loads(out.stdout):
        path = Path(match["file"]).resolve().relative_to(base.resolve()).as_posix()
        line = match["range"]["start"]["line"] + 1
        # A fix's replacement, when ast-grep gives one, after a tab.
        key = "\t".join(filter(None, [f"{path}:{line}", match.get("replacement")]))
        matches.setdefault(match["ruleId"], set()).add(key)
    return matches


def differences(folder: str, expected: dict[str, set[str]],
                matches: dict[str, set[str]]) -> int:
    """Print how MATCHES differ from EXPECTED; return 1 if they do, else 0."""
    status = 0
    for rule, wanted in expected.items():
        got = matches.get(rule, set())
        if got != wanted:
            status = 1
            missing, unexpected = sorted(wanted - got), sorted(got - wanted)
            sys.stderr.write(f"{folder} {rule}: missing {missing}, "
                             f"unexpected {unexpected}\n")
    return status


def jinja_checks(work: Path, folder: str, name: str) -> int:
    """Check patterns.yml and the else view with FOLDER's parser; return the status."""
    have = features(folder)
    chosen = [p for p in patterns() if p[1] is None or p[1] in have]
    rules = "\n---\n".join(p[3] for p in chosen).replace("language: dbtpragmatic",
                                                         f"language: {name}")
    expected = {p[0]: p[2] for p in chosen}
    status = differences(folder, expected, scan(work, rules, FIXTURES))
    source = SOURCE.replace("dbtpragmatic", name)
    command = [sys.executable, "-I", str(ROOT / "else-view" / "else_view.py"),
               str(ELSE), "--blank"]
    blank = subprocess.run(command, capture_output=True, check=True, timeout=60).stdout
    (work / "view").mkdir()
    (work / "view" / ELSE.name).write_bytes(blank)
    status |= differences(folder, {"else-source": set()}, scan(work, source, ELSE))
    in_view = {"else-source": {f"{ELSE.name}:5"}}
    return status | differences(f"{folder}, else view", in_view,
                                scan(work, source, work / "view"))


def main() -> int:
    """Check every parser; return the exit status."""
    version = json.loads((ROOT / "tree-sitter.json").read_text())["metadata"]["version"]
    rules, expected = recipes()
    status = 0
    for folder, symbol, name, jinja in PARSERS:
        kebab = "dbt-pragmatic" if folder == "standard" else f"dbt-pragmatic-{folder}"
        library = ROOT / "dist" / version / f"libtree-sitter-{kebab}.so"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "sgconfig.yml").write_text(
                f"customLanguages:\n  {name}:\n"
                f"    libraryPath: {json.dumps(str(library))}\n"
                f"    extensions: [sql]\n    languageSymbol: {symbol}\n"
                "    expandoChar: µ\n",
            )
            if jinja:
                status |= jinja_checks(work, folder, name)
                named = rules.replace("language: dbtpragmatic", f"language: {name}")
                status |= differences(f"{folder}, recipes", expected,
                                      scan(work, named, RECIPES))
            else:
                cast = CAST.replace("dbtpragmatic", name)
                status |= differences(folder, {"plain-cast": {"stg_orders.sql:11"}},
                                      scan(work, cast, COMPILED))
    return status


if __name__ == "__main__":
    sys.exit(main())

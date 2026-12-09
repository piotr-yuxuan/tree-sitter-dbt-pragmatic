#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Check ast-grep's patterns of patterns.yml with each Jinja parser of dist/.

Run after `make dist`; exits non-zero when a pattern's matches on
test/fixtures/ differ from those it expects, printing the difference.
ast-grep takes a custom language's name as a file type, which must be
letters and digits: `dbtpragmatic` names `dbt_pragmatic`.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FIXTURES = ROOT / "test" / "fixtures"
# Folder, C symbol of the language, name for ast-grep.
PARSERS = [
    ("standard", "tree_sitter_dbt_pragmatic", "dbtpragmatic"),
    ("snowflake", "tree_sitter_dbt_pragmatic_snowflake", "dbtpragmaticsnowflake"),
]
ID = re.compile(r"^id: ([\w-]+)$", re.MULTILINE)
ENABLED_BY = re.compile(r"^  enabled_by: (heads|statement)$", re.MULTILINE)
EXPECT = re.compile(r"^    - ([\w/.-]+:\d+)$", re.MULTILINE)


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


def features(folder: str) -> set[str]:
    """Return the features of the parser of FOLDER that patterns may need."""
    have = set()
    if re.search(r"heads: *true", (ROOT / folder / "grammar.js").read_text()):
        have.add("heads")
    if '"type": "statement"' in (ROOT / folder / "src" / "node-types.json").read_text():
        have.add("statement")
    return have


def scan(work: Path, rules: str) -> dict[str, set[str]]:
    """Return, per pattern's id, the `path:line` that RULES match in the fixtures."""
    (work / "rules.yml").write_text(rules)
    command = [shutil.which("ast-grep") or "ast-grep", "scan", "--custom-languages",
               "allow", "-c", "sgconfig.yml", "--rule", "rules.yml", "--json=compact",
               str(FIXTURES)]
    out = subprocess.run(command, cwd=work, capture_output=True, text=True,
                         check=True, timeout=120)
    matches: dict[str, set[str]] = {}
    for match in json.loads(out.stdout):
        path = Path(match["file"]).resolve().relative_to(FIXTURES).as_posix()
        line = match["range"]["start"]["line"] + 1
        matches.setdefault(match["ruleId"], set()).add(f"{path}:{line}")
    return matches


def main() -> int:
    """Check every pattern with every parser; return the exit status."""
    version = json.loads((ROOT / "tree-sitter.json").read_text())["metadata"]["version"]
    status = 0
    for folder, symbol, name in PARSERS:
        kebab = "dbt-pragmatic" if folder == "standard" else f"dbt-pragmatic-{folder}"
        library = ROOT / "dist" / version / f"libtree-sitter-{kebab}.so"
        have = features(folder)
        chosen = [p for p in patterns() if p[1] is None or p[1] in have]
        language = f"language: {name}"
        rules = "\n---\n".join(p[3].replace("language: dbtpragmatic", language)
                               for p in chosen)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "sgconfig.yml").write_text(
                f"customLanguages:\n  {name}:\n"
                f"    libraryPath: {json.dumps(str(library))}\n"
                f"    extensions: [sql]\n    languageSymbol: {symbol}\n"
                "    expandoChar: µ\n",
            )
            matches = scan(work, rules)
        for pattern, _, expected, _ in chosen:
            got = matches.get(pattern, set())
            if got != expected:
                status = 1
                missing, unexpected = sorted(expected - got), sorted(got - expected)
                sys.stderr.write(f"{folder} {pattern}: missing {missing}, "
                                 f"unexpected {unexpected}\n")
    return status


if __name__ == "__main__":
    sys.exit(main())

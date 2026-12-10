#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Measure conform's verdicts and fixes on the pinned projects.

Usage: bench/conform [CORPUS [HELDOUT]]

CORPUS is the corpus's clones, $DBT_PRAGMATIC_CORPUS by default; HELDOUT the
held-out set's, read only when given. Per family and set, each failing
file's rule and class are compared with bench/conform-rules.tsv, and the
clean files are counted as bench/run counts them: as they are, then as
`fix` and `fix --set-blocks` leave them with that family. Prints, per
family and set:

    FAMILY SET: right N (unknown N), wrong N, unlisted N, missing N
    FAMILY SET: clean as is N, fix N, fix --set-blocks N

the right ones counting the unknown that the table expects; each wrong,
unlisted or missing file goes to stderr. Exits 1 on one of the corpus: the
held-out set is reported only, never gated (plan 019, decision 20).
"""

import itertools
import os
import sys
from collections import Counter
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "conform"))
import projects
import trees

import conform

HERE = Path(__file__).resolve().parent
# Each set's list of projects.
LISTS = {"corpus": HERE / "corpus.tsv", "heldout": HERE / "heldout.tsv"}
TABLE = HERE / "conform-rules.tsv"
# The families that a row's `fails` names.
FAILS = {"both": {"standard", "snowflake"}, "snowflake": {"snowflake"}}
UNKNOWN = ("unknown", "none of the above")


def expected(name: str, family: str) -> dict[str, tuple[str, str]]:
    """Return the table's rule and class of each file of NAME failing with FAMILY."""
    rows = [line.split("\t") for line in TABLE.read_text().splitlines()[1:]]
    return {r[0]: (r[2], r[3]) for r in rows
            if r[0].startswith(f"{name}/") and family in FAILS[r[1]]}


def verdicts(name: str, folder: Path, family: str,
             parsers: dict[str, tree_sitter.Parser], *,
             set_blocks: bool | None) -> tuple[dict[str, tuple[str, str]], int]:
    """Return each failing file's rule and class, and how many files are clean.

    The files of the set NAME under FOLDER, read with FAMILY: as they are
    when SET_BLOCKS is None, else as `fix` leaves them, with --set-blocks
    if SET_BLOCKS; each rule reads a file's path within its project, as
    `conform.within` gives it. Clean as bench/run counts it: no ERROR or
    MISSING node.
    """
    failing, clean = {}, 0
    for _, relative in projects.files(folder, LISTS[name]):
        source = (folder / relative).read_bytes()
        inside = conform.within(folder / relative)
        if set_blocks is not None:
            source, _ = conform.repair(source, inside, parsers, family,
                                       set_blocks=set_blocks)
        finding = conform.examine(source, inside, parsers, family)
        clean += finding is None
        if finding is not None:
            failing[f"{name}/{relative}"] = (finding.rule, finding.klass)
    return failing, clean


def compare(want: dict[str, tuple[str, str]], got: dict[str, tuple[str, str]]
            ) -> tuple[dict[str, int], list[str]]:
    """Return the counts of WANT against GOT, and a line per fault.

    Right, unknown among the right, wrong, unlisted (failing, not in the
    table) and missing (in the table, not failing); a fault is any but right.
    """
    outcomes = {p: "missing" if p not in got else "unlisted" if p not in want
                else "right" if got[p] == want[p] else "wrong"
                for p in want.keys() | got.keys()}
    counts = dict.fromkeys(["right", "wrong", "unlisted", "missing"], 0)
    counts |= Counter(outcomes.values())
    counts["unknown"] = sum(got.get(p) == w == UNKNOWN for p, w in want.items())
    return counts, [f"{p}: expected {want.get(p)}, got {got.get(p)}"
                    for p, outcome in sorted(outcomes.items()) if outcome != "right"]


def main() -> int:
    """Print the verdicts and the clean counts; return 1 on a fault of the corpus."""
    arguments = sys.argv[1:]
    corpus = arguments[0] if arguments else os.environ.get("DBT_PRAGMATIC_CORPUS")
    if len(arguments) > len(LISTS) or not corpus:
        sys.exit(__doc__)
    parsers = {f: tree_sitter.Parser(trees.language(f)) for f in conform.LIBRARIES}
    status = 0
    sets = zip(LISTS, [corpus, *arguments[1:]], strict=False)
    for (name, folder), family in itertools.product(sets, conform.LIBRARIES):
        (got, clean), (_, fixed), (_, wrapped) = [
            verdicts(name, Path(folder), family, parsers, set_blocks=s)
            for s in (None, False, True)]
        counts, faults = compare(expected(name, family), got)
        sys.stdout.write(
            f"{family} {name}: right {counts['right']} (unknown {counts['unknown']}),"
            f" wrong {counts['wrong']}, unlisted {counts['unlisted']},"
            f" missing {counts['missing']}\n"
            f"{family} {name}: clean as is {clean}, fix {fixed},"
            f" fix --set-blocks {wrapped}\n")
        sys.stderr.writelines(f"{family} {fault}\n" for fault in faults)
        status |= bool(faults) and name == "corpus"
    return status


if __name__ == "__main__":
    sys.exit(main())

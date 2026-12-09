#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Compare bench/run's rows with a parser's baseline, and raise it.

Usage: bench/baseline PARSER ROWS [--raise]

ROWS is bench/run PARSER's output; the baseline, bench/baseline/PARSER.tsv.
A regression is a file clean in the baseline that is not now, or that
gained loose or rest bytes, or lost structured `{{ }}`. Prints each
regression, marked accepted when bench/accepted-losses.tsv lists its path;
the files gained; the files whose tree changed, for the commit's message.
Exits 1 on a regression not accepted. With --raise, and none, writes ROWS
as the new baseline: baselines are only raised.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CELLS = 10
CLEAN, LOOSE, REST, STRUCTURED, HASH = 3, 4, 5, 6, 9


def read(path: Path) -> dict[str, list[str]]:
    """Return the rows of PATH by file, each checked to have its ten cells."""
    rows = {}
    for number, line in enumerate(path.read_text().splitlines(), 1):
        cells = line.split("\t")
        if len(cells) != CELLS or cells[CLEAN] not in ("0", "1"):
            message = f"{path}:{number}: not a row of bench/run"
            raise SystemExit(message)
        rows[cells[1]] = cells
    return rows


def regressed(old: list[str], new: list[str]) -> bool:
    """Return whether the file of baseline row OLD regressed in row NEW."""
    if old[CLEAN] != "1":
        return False
    return (new[CLEAN] != "1" or int(new[LOOSE]) > int(old[LOOSE])
            or int(new[REST]) > int(old[REST])
            or int(new[STRUCTURED]) < int(old[STRUCTURED]))


def report(new: dict[str, list[str]], old: dict[str, list[str]],
           accepted: set[str]) -> int:
    """Print how NEW's rows differ from OLD's; return the regressions refused."""
    refused = 0
    for path, row in new.items():
        before = old.get(path)
        if before is None:
            continue
        if regressed(before, row):
            mark = "accepted" if path in accepted else "REGRESSION"
            refused += mark == "REGRESSION"
            sys.stdout.write(f"{mark}\t{path}\n")
        elif before[CLEAN] == "0" and row[CLEAN] == "1":
            sys.stdout.write(f"gained\t{path}\n")
        if before[HASH] != row[HASH]:
            sys.stderr.write(f"tree changed\t{path}\n")
    return refused


def main() -> int:
    """Report the comparison; raise the baseline if asked; return the status."""
    arguments = sys.argv[1:]
    if len(arguments) not in (2, 3) or arguments[2:] not in ([], ["--raise"]):
        sys.exit(__doc__)
    baseline = HERE / "baseline" / f"{Path(arguments[0]).name}.tsv"
    new = read(Path(arguments[1]))
    old = read(baseline) if baseline.exists() else {}
    accepted = {line.split("\t")[0]
                for line in (HERE / "accepted-losses.tsv").read_text().splitlines()}
    if report(new, old, accepted):
        return 1
    if arguments[2:]:
        baseline.write_text(Path(arguments[1]).read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())

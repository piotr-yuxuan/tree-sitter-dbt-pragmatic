#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Print bench/run's rows as a table per project, in Markdown.

Usage: bench/table ROWS

Per project and in all: files, models and macros clean of all, and the
share of the `{{ }}` of clean files fully structured.
"""

import sys
from collections import defaultdict
from pathlib import Path

CELLS = 10


def totals(rows: Path) -> dict[str, list[int]]:
    """Return the sums of ROWS per project and in all, under the key "all".

    Each: files, clean, models, models clean, macros, macros clean,
    structured `{{ }}`, all `{{ }}`.
    """
    sums: dict[str, list[int]] = defaultdict(lambda: [0] * 8)
    for line in rows.read_text().splitlines():
        cells = line.split("\t")
        if len(cells) != CELLS:
            sys.exit(f"not a row of bench/run: {line[:80]}")
        clean = int(cells[3])
        kind = 4 if cells[2] == "macro" else 2  # where its kind's two sums are
        counts = [1, clean, 0, 0, 0, 0, int(cells[6]), sum(map(int, cells[6:9]))]
        counts[kind:kind + 2] = [1, clean]
        for key in (cells[0], "all"):
            sums[key] = [a + b for a, b in zip(sums[key], counts, strict=True)]
    return sums


def main() -> int:
    """Print the table; return the exit status."""
    if len(sys.argv) != 2:  # noqa: PLR2004 ROWS
        sys.exit(__doc__)
    sums = totals(Path(sys.argv[1]))
    sys.stdout.write("| Project | Files | Clean | Models | Macros "
                     "| `{{ }}` structured |\n|---|---:|---:|---:|---:|---:|\n")
    for project in [*sorted(k for k in sums if k != "all"), "all"]:
        n, c, mo, moc, ma, mac, s, t = sums[project]
        share = f"{100 * s / t:.1f}%" if t else "none"
        clean = f"{c} ({100 * c / n:.1f}%)"
        cells = [project, str(n), clean, f"{moc}/{mo}", f"{mac}/{ma}", share]
        sys.stdout.write("| " + " | ".join(cells) + " |\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Compare the speed of two parsers on a corpus, as decision 10 asks.

Usage: bench/speed BASE OTHER [TSV [DIR]]   (TSV and DIR as bench/run)

Five rounds, interleaved: in each, BASE then OTHER parse every file, in
one process, the corpus read beforehand. A run's speed is its total bytes
over its total parse time; a round's ratio, OTHER's speed over BASE's.
Prints on stdout `ratio R`, the median of the rounds; `spread LOW HIGH`,
their lowest and highest; `p99_base MS` and `p99_other MS`, the 99th
percentile of the time to parse one file, over every run of the parser.
"""

import statistics
import sys
import time
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import projects
import trees

ROUNDS = 5
PERCENTILE = 99


def run(parser: tree_sitter.Parser, texts: list[bytes], times: list[float]) -> float:
    """Parse every text; append each one's time to TIMES; return bytes per second."""
    total = 0.0
    for text in texts:
        start = time.perf_counter()
        parser.parse(text)
        elapsed = time.perf_counter() - start
        times.append(elapsed)
        total += elapsed
    return sum(map(len, texts)) / total


def main() -> int:
    """Print the ratio, its spread and the slowest files; return the status."""
    arguments, tsv, corpus = projects.command_line(__doc__, 2)
    texts = [(corpus / p).read_bytes() for _, p in projects.files(corpus, tsv)]
    base, other = (tree_sitter.Parser(trees.language(name)) for name in arguments[:2])
    times: tuple[list[float], list[float]] = ([], [])
    ratios = []
    for _ in range(ROUNDS):
        speed = run(base, texts, times[0])
        ratios.append(run(other, texts, times[1]) / speed)
    p99 = [statistics.quantiles(t, n=100)[PERCENTILE - 1] * 1000 for t in times]
    sys.stdout.write(f"ratio {statistics.median(ratios):.3f}\n")
    sys.stdout.write(f"spread {min(ratios):.3f} {max(ratios):.3f}\n")
    sys.stdout.write(f"p99_base {p99[0]:.3f}\np99_other {p99[1]:.3f}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

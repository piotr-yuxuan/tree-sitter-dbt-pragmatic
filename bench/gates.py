#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Decide whether tag heads ship: the gates of decision 10 of plan 019.

Usage: bench/gates PARSER [TSV [DIR]]   (PARSER: standard or snowflake)

Builds PARSER's family with heads off and on, under build/variants/, and
compares them on the corpus. Prints on stdout:

    lost N         files clean with heads off and not on, and files whose
                   structured `{{ }}` or clean state heads lose
    ratio R        the speed of heads on over off, bench/speed's median
    spread LOW HIGH, p99_base MS, p99_other MS, as bench/speed prints them
    missed N, missed_in_heads N: bench/refs with heads on

Heads pass when lost is 0 and ratio is at least 0.75. The files lost go to
stderr.
"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import builds
import projects

HERE = Path(__file__).resolve().parent
CLEAN, STRUCTURED = 3, 6


def rows(parser: Path, tsv: Path, corpus: Path) -> dict[str, list[str]]:
    """Return bench/run's rows of PARSER by path."""
    out = subprocess.run([sys.executable, "-I", str(HERE / "run.py"), str(parser),
                          str(tsv), str(corpus)], capture_output=True, text=True,
                         check=True, timeout=1800).stdout
    return {line.split("\t")[1]: line.split("\t") for line in out.splitlines()}


def main() -> int:
    """Print the gates' figures; return the exit status."""
    arguments, tsv, corpus = projects.command_line(__doc__, 1)
    family = "snowflake" if Path(arguments[0]).name == "snowflake" else "standard"
    off, on = (builds.variant(f"gates-{family}-{'on' if heads else 'off'}",
                              {"family": family, "jinja": True, "heads": heads})
               for heads in (False, True))
    before, after = rows(off, tsv, corpus), rows(on, tsv, corpus)
    lost = 0
    for path, old in before.items():
        new = after[path]
        worse = new[CLEAN] != "1" or int(new[STRUCTURED]) < int(old[STRUCTURED])
        if old[CLEAN] == "1" and worse:
            lost += 1
            sys.stderr.write(f"lost: {path}\n")
    sys.stdout.write(f"lost {lost}\n")
    for script, extra in (("speed.py", [str(off), str(on)]), ("refs.py", [str(on)])):
        command = [sys.executable, "-I", str(HERE / script), *extra,
                   str(tsv), str(corpus)]
        out = subprocess.run(command, capture_output=True, text=True, check=True,
                             timeout=3600).stdout
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

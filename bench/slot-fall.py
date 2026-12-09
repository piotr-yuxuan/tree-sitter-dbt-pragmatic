#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Measure where the slots go when tag heads are added, part by part.

Usage: bench/slot-fall

Builds the standard parser with heads off (base), with each of the three
parts of heads (comment, tag-sequence, heads), with each pair, and with all
three (all), under build/variants/; writes `build<TAB>slots` per build to
bench/slot-fall.tsv, and prints it with each build's states.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import builds
import slots

HERE = Path(__file__).resolve().parent
BUILDS = {
    "base": [],
    "all": ["comment", "tag-sequence", "heads"],
    "comment": ["comment"],
    "tag-sequence": ["tag-sequence"],
    "heads": ["heads"],
    "comment+tag-sequence": ["comment", "tag-sequence"],
    "comment+heads": ["comment", "heads"],
    "tag-sequence+heads": ["tag-sequence", "heads"],
}


def main() -> int:
    """Build every variant, write the table; return the exit status."""
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    rows = []
    for name, parts in BUILDS.items():
        options = {"family": "standard", "jinja": True, "heads": parts}
        sizes = slots.tables(builds.variant(f"slot-fall-{name}", options))
        rows.append(f"{name}\t{sizes['slots']}\n")
        sys.stdout.write(f"{name}\tslots {sizes['slots']}\tstates {sizes['states']}\t"
                         f"large {sizes['large']}\tshift {sizes['shift']}\n")
    (HERE / "slot-fall.tsv").write_text("".join(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())

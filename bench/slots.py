#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Print the size of each parser's tables, from its generated parser.c.

Usage: bench/slots [FOLDER...]   (the parsers of tree-sitter.json by default)

Per parser: states, large states, the slots its parse actions take out of
the 65,535 that a 16-bit index allows, its actions by kind, the entries not
reusable, and the conflicts its grammar declares. Fails when the states or
the slots pass 32,767, half of what the tables allow.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 32_767
ENTRY = re.compile(r"\[(\d+)\] = \{\.entry = \{\.count = (\d+), \.reusable = (\w+)\}\}")
ACTION = re.compile(r"\b(SHIFT_REPEAT|SHIFT_EXTRA|SHIFT|REDUCE|RECOVER|ACCEPT_INPUT)\(")


def tables(folder: Path) -> dict[str, int]:
    """Return the sizes of FOLDER's tables, read from its parser.c."""
    text = (folder / "src" / "parser.c").read_text()
    sizes = {
        "states": int(re.search(r"#define STATE_COUNT (\d+)", text)[1]),
        "large": int(re.search(r"#define LARGE_STATE_COUNT (\d+)", text)[1]),
    }
    start = text.index("ts_parse_actions[] = {")
    actions = text[start:text.index("\n};", start)]
    entries = ENTRY.findall(actions)
    index, count, _ = entries[-1]
    sizes["slots"] = int(index) + 1 + int(count)
    kinds = ACTION.findall(actions)
    sizes["shift"] = kinds.count("SHIFT")
    sizes["reduce"] = kinds.count("REDUCE")
    sizes["not_reusable"] = sum(reusable == "false" for _, _, reusable in entries)
    grammar = json.loads((folder / "src" / "grammar.json").read_text())
    sizes["conflicts"] = len(grammar.get("conflicts", []))
    return sizes


def main() -> int:
    """Print each parser's tables; return 1 if one is over the limit."""
    config = json.loads((ROOT / "tree-sitter.json").read_text())
    folders = sys.argv[1:] or [g["path"] for g in config["grammars"]]
    status = 0
    for name in folders:
        folder = Path(name) if Path(name).is_absolute() else ROOT / name
        sizes = tables(folder)
        cells = " ".join(f"{key} {value}" for key, value in sizes.items())
        sys.stdout.write(f"{name}\t{cells}\n")
        if sizes["states"] > LIMIT or sizes["slots"] > LIMIT:
            sys.stderr.write(f"{name}: over {LIMIT} states or slots\n")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())

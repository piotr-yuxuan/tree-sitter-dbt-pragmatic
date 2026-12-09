#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Compare a parser with spike 4 on spike 3's first corpus, local files.

Usage: bench/first PARSER
       bench/first --snapshot REFERENCE LIST...

$DBT_PRAGMATIC_FIRST_LISTS holds the snapshot: one NAME.tsv per list, a
row per file, `path<TAB>sha256<TAB>clean`, clean as the reference parser
(spike 4's standard) read it when the snapshot was made. --snapshot writes
it from LIST files of paths, one per line.

PARSER's run prints `lost N` on stdout: files clean in the snapshot that
are not now, outside bench/accepted-losses.tsv. On stderr, the files lost,
those gained, and those whose hash moved or that are gone: reported, not
counted, since the first corpus is not pinned.
"""

import hashlib
import os
import sys
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trees

HERE = Path(__file__).resolve().parent
# What a file is, by (clean in the snapshot, clean now, an accepted loss).
VERDICTS = {
    ("1", False, False): "lost",
    ("1", False, True): "lost, accepted",
    ("0", True, False): "gained",
    ("0", True, True): "gained",
}


def lists() -> Path:
    """Return the snapshot's folder, from $DBT_PRAGMATIC_FIRST_LISTS."""
    folder = os.environ.get("DBT_PRAGMATIC_FIRST_LISTS")
    if not folder or not Path(folder).is_dir():
        sys.exit("DBT_PRAGMATIC_FIRST_LISTS is not a folder")
    return Path(folder)


def snapshot(reference: str, sources: list[str]) -> None:
    """Write the snapshot of each list of SOURCES, read with REFERENCE."""
    parser = tree_sitter.Parser(trees.language(reference))
    for source in sources:
        rows = []
        for path in Path(source).read_text().splitlines():
            text = Path(path).read_bytes()
            clean = not parser.parse(text).root_node.has_error
            rows.append(f"{path}\t{hashlib.sha256(text).hexdigest()}\t{int(clean)}\n")
        (lists() / f"{Path(source).stem}.tsv").write_text("".join(rows))


def compare(name: str) -> int:
    """Print the files that the parser NAME lost against the snapshot; return 0."""
    parser = tree_sitter.Parser(trees.language(name))
    accepted = {line.split("\t")[0]
                for line in (HERE / "accepted-losses.tsv").read_text().splitlines()}
    lost = 0
    for tsv in sorted(lists().glob("*.tsv")):
        for row in tsv.read_text().splitlines():
            path, digest, was = row.split("\t")
            file = Path(path)
            text = file.read_bytes() if file.is_file() else None
            if text is None or hashlib.sha256(text).hexdigest() != digest:
                sys.stderr.write(f"moved or gone, not counted: {path}\n")
                continue
            clean = not parser.parse(text).root_node.has_error
            label = VERDICTS.get((was, clean, path in accepted))
            if label:
                sys.stderr.write(f"{label}: {path}\n")
            lost += label == "lost"
    sys.stdout.write(f"lost {lost}\n")
    return 0


def main() -> int:
    """Snapshot or compare, as the arguments say."""
    arguments = sys.argv[1:]
    if arguments[:1] == ["--snapshot"] and len(arguments) > 2:  # noqa: PLR2004
        snapshot(arguments[1], arguments[2:])
        return 0
    if len(arguments) != 1:
        sys.exit(__doc__)
    return compare(arguments[0])


if __name__ == "__main__":
    sys.exit(main())

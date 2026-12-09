# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""The projects of a corpus list, and their .sql files once fetched."""

import os
import re
import sys
from pathlib import Path

# OWNER/REPO, then a full commit.
ROW = re.compile(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)\t([0-9a-f]{40})")


def read(tsv: Path) -> list[tuple[str, str]]:
    """Return TSV's (OWNER/REPO, commit) rows; comments and blank lines skipped."""
    rows = []
    for number, line in enumerate(tsv.read_text().splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        match = ROW.fullmatch(line)
        if not match:
            message = f"{tsv}:{number}: not OWNER/REPO<TAB>commit"
            raise SystemExit(message)
        rows.append((f"{match[1]}/{match[2]}", match[3]))
    return rows


def folder(project: str) -> str:
    """Return the folder of PROJECT in a corpus: OWNER__REPO."""
    return project.replace("/", "__")


def files(corpus: Path, tsv: Path) -> list[tuple[str, str]]:
    """Return (project, path) of every .sql file of TSV's projects under CORPUS.

    PATH is relative to CORPUS, so that it names one file across projects;
    `.git/` is left out. A missing project is an error, not an empty one.
    """
    found = []
    for project, _ in read(tsv):
        root = corpus / folder(project)
        if not root.is_dir():
            message = f"{root}: missing; run bench/fetch"
            raise SystemExit(message)
        for path in sorted(root.rglob("*.sql")):
            relative = path.relative_to(corpus)
            if ".git" not in relative.parts and path.is_file():
                found.append((project, relative.as_posix()))
    return found


def command_line(usage: str, fixed: int) -> tuple[list[str], Path, Path]:
    """Return the FIXED first arguments, the corpus list and the corpus's folder.

    The arguments are FIXED, then optionally TSV, bench/corpus.tsv by
    default, and DIR, $DBT_PRAGMATIC_CORPUS by default; else exit with USAGE.
    """
    arguments = sys.argv[1:]
    if not fixed <= len(arguments) <= fixed + 2:
        sys.exit(usage)
    rest = arguments[fixed:]
    tsv = Path(rest[0]) if rest else Path(__file__).parent / "corpus.tsv"
    corpus = rest[1] if rest[1:] else os.environ.get("DBT_PRAGMATIC_CORPUS")
    if not corpus or not Path(corpus).is_dir():
        sys.exit("DBT_PRAGMATIC_CORPUS is not a folder")
    return arguments[:fixed], tsv, Path(corpus)


def kind(path: str) -> str:
    """Return a file's kind: a macro under a `macros/` folder, else a model."""
    return "macro" if "/macros/" in path else "model"

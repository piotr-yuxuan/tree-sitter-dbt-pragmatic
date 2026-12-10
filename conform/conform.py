#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Report the dbt files that the grammar cannot read; fix the few a text edit fixes.

Usage: conform.py check [--family F] [--library-dir DIR] [--exclude GLOB]... PATH...
       conform.py fix [--set-blocks] [--diff] [the same options] PATH...
       conform.py rules

PATH is a file, or a folder walked for .sql files, target/, dbt_packages/,
logs/ and .git/ left out. For each file that the project's family,
standard by default, cannot parse, `check` prints a line at its first
error, its column counted in characters from 1:

    PATH:LINE:COLUMN: SEVERITY: MESSAGE [RULE]

It exits 1 if a line is a warning, else 0, and 2 on a usage or
environment error. `rules` prints a line per rule: its id, class, severity
and fix, apart by tabs. docs/reference/conform.md says more.
"""

import argparse
import ctypes
import fnmatch
import json
import os
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

import tree_sitter

ROOT = Path(__file__).resolve().parent.parent
# The guide that each diagnostic points to, from the root of the repository.
HOWTO = "docs/how-to/tune-a-project.md"
# Each family's library in dist/VERSION/, by its name in the grammar.
LIBRARIES = {"standard": "dbt_pragmatic", "snowflake": "dbt_pragmatic_snowflake"}
OTHER = {"standard": "snowflake", "snowflake": "standard"}
# Folders a walk leaves out: dbt's output, installed packages, logs, git's.
SKIPPED = {"target", "dbt_packages", "logs", ".git"}


class CommandError(Exception):
    """A usage or environment error, reported with exit status 2."""


class Finding(NamedTuple):
    """What a rule found at a failing file's first error.

    OFFSET is where it is reported, the first error's start; WHERE is what
    a fix edits, -1 for none.
    """

    rule: str
    klass: str
    note: str
    offset: int
    where: int = -1


class Rule(NamedTuple):
    """A rule: its class, severity, fix, the guide's section, its test."""

    klass: str
    severity: str
    fix: str
    section: str
    match: Callable[..., Finding | None] | None


# The rules, tried in this order; the first that matches decides.
RULES: dict[str, Rule] = {
    "unknown": Rule("none of the above", "warning", "no", "Triage", None),
}


def nodes(node: tree_sitter.Node) -> Iterator[tree_sitter.Node]:
    """Yield NODE and every node under it, named or not, in preorder."""
    cursor = node.walk()
    while True:
        yield cursor.node
        if cursor.goto_first_child():
            continue
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return


def first_error(root: tree_sitter.Node) -> tree_sitter.Node | None:
    """Return ROOT's first ERROR or MISSING node, followed down, or None.

    The first in preorder, as `tree-sitter parse --cst` lists them, then its
    first such descendant, and so on.
    """
    found = next((n for n in nodes(root) if n.is_error or n.is_missing), None)
    while found is not None:
        deeper = next((n for n in nodes(found)
                       if n != found and (n.is_error or n.is_missing)), None)
        if deeper is None:
            return found
        found = deeper
    return None


def position(source: bytes, offset: int) -> tuple[int, int]:
    """Return the line and the column of OFFSET in SOURCE, from 1, in characters."""
    start = source.rfind(b"\n", 0, offset) + 1
    column = len(source[start:offset].decode(errors="replace")) + 1
    return source.count(b"\n", 0, offset) + 1, column


def examine(source: bytes, parsers: dict[str, tree_sitter.Parser],
            family: str) -> Finding | None:
    """Return the finding at SOURCE's first error with FAMILY, None when clean."""
    error = first_error(parsers[family].parse(source).root_node)
    if error is None:
        return None
    return Finding("unknown", RULES["unknown"].klass,
                   "no rule matches the first error", error.start_byte)


def report(path: str, source: bytes, finding: Finding) -> str:
    """Return the line that `check` prints for FINDING in SOURCE at PATH."""
    rule = RULES[finding.rule]
    line, column = position(source, finding.offset)
    return (f'{path}:{line}:{column}: {rule.severity}: {finding.klass}: {finding.note};'
            f' see "{rule.section}" in {HOWTO} [{finding.rule}]')


def libraries(directory: Path | None) -> dict[str, tree_sitter.Parser]:
    """Return each family's parser, from DIRECTORY or the checkout's dist/VERSION/."""
    if directory is None:
        try:
            meta = json.loads((ROOT / "tree-sitter.json").read_text())["metadata"]
        except (OSError, ValueError, KeyError) as error:
            message = f"{ROOT / 'tree-sitter.json'}: no version: {error}"
            raise CommandError(message) from error
        directory = ROOT / "dist" / meta["version"]
    parsers = {}
    for family, name in LIBRARIES.items():
        library = directory / f"libtree-sitter-{name.replace('_', '-')}.so"
        try:
            loaded = ctypes.cdll.LoadLibrary(str(library))
            function = getattr(loaded, f"tree_sitter_{name}")
            function.restype = ctypes.c_void_p
            capsule = ctypes.pythonapi.PyCapsule_New
            capsule.restype = ctypes.py_object
            capsule.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
            language = tree_sitter.Language(
                capsule(function(), b"tree_sitter.Language", None))
        except (OSError, AttributeError, ValueError) as error:
            message = f"{library}: cannot load ({error}); run make dist"
            raise CommandError(message) from error
        parsers[family] = tree_sitter.Parser(language)
    return parsers


def walk(paths: list[Path], excludes: list[str]) -> list[Path]:
    """Return the files of PATHS: a file as given, a folder's .sql files.

    A folder is walked in order, SKIPPED left out; a path that matches a
    pattern of EXCLUDES, as fnmatch reads it, is left out.
    """
    found = []
    for path in paths:
        if path.is_dir():
            for folder, subfolders, names in os.walk(path):
                subfolders[:] = sorted(set(subfolders) - SKIPPED)
                found.extend(Path(folder, name) for name in sorted(names)
                             if name.endswith(".sql"))
        elif path.is_file():
            found.append(path)
        else:
            message = f"{path}: no such file or folder"
            raise CommandError(message)
    return [p for p in found
            if not any(fnmatch.fnmatch(p.as_posix(), g) for g in excludes)]


def run(options: argparse.Namespace, parsers: dict[str, tree_sitter.Parser]) -> int:
    """Check each file of OPTIONS; return 1 if a line is a warning, else 0."""
    warned = False
    for path in walk(options.paths, options.exclude):
        try:
            source = path.read_bytes()
        except OSError as error:
            message = f"{path}: {error.strerror}"
            raise CommandError(message) from error
        finding = examine(source, parsers, options.family)
        if finding is not None:
            sys.stdout.write(report(str(path), source, finding) + "\n")
            warned |= RULES[finding.rule].severity == "warning"
    return int(warned)


def main(argv: list[str] | None = None,
         parsers: dict[str, tree_sitter.Parser] | None = None) -> int:
    """Run the command line ARGV; PARSERS, if given, stand for the libraries."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--family", choices=LIBRARIES, default="standard")
    common.add_argument("--library-dir", type=Path)
    common.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    common.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    parser = argparse.ArgumentParser(prog="conform.py",
                                     description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", parents=[common])
    commands.add_parser("rules")
    options = parser.parse_args(argv)
    if options.command == "rules":
        for name, rule in RULES.items():
            sys.stdout.write(f"{name}\t{rule.klass}\t{rule.severity}\t{rule.fix}\n")
        return 0
    try:
        return run(options, parsers or libraries(options.library_dir))
    except CommandError as error:
        sys.stderr.write(f"conform.py: {error}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())

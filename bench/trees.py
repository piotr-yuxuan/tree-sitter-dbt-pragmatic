# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""A parser's library, built and loaded, and what its trees hold.

A parser is a folder with a generated src/: one of the repository's, or a
variant that a bench script generated under build/.
"""

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

import tree_sitter

ROOT = Path(__file__).resolve().parent.parent
# The loose text of a command or a set operation is its own; elsewhere stray.
KEEPS_LOOSE = {"command", "set_operation"}


def folder(parser: str) -> Path:
    """Return the folder of PARSER, a folder of the repository or a path."""
    path = Path(parser)
    found = path if path.is_absolute() else ROOT / path
    if not (found / "src" / "parser.c").is_file():
        message = f"{found}: no src/parser.c; run make generate"
        raise SystemExit(message)
    return found


def language(parser: str) -> tree_sitter.Language:
    """Return the language of PARSER, its library built if out of date."""
    src = folder(parser) / "src"
    name = json.loads((src / "grammar.json").read_text())["name"]
    sources = [src / "parser.c", src / "scanner.c", src / "scanner.h"]
    key = hashlib.sha256(str(src).encode()).hexdigest()[:12]
    library = ROOT / "build" / "bench" / f"{name}-{key}.so"
    newest = max(p.stat().st_mtime for p in sources if p.exists())
    if not library.exists() or library.stat().st_mtime < newest:
        library.parent.mkdir(parents=True, exist_ok=True)
        partial = library.with_suffix(f".{os.getpid()}.tmp")
        compiler = shutil.which("cc") or "/usr/bin/cc"
        command = [compiler, "-shared", "-fPIC", "-O2", "-I", str(src),
                   str(src / "parser.c"), str(src / "scanner.c"), "-o", str(partial)]
        subprocess.run(command, check=True, timeout=600)
        partial.replace(library)
    function = getattr(ctypes.cdll.LoadLibrary(str(library)), f"tree_sitter_{name}")
    function.restype = ctypes.c_void_p
    capsule = ctypes.pythonapi.PyCapsule_New
    capsule.restype = ctypes.py_object
    capsule.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
    return tree_sitter.Language(capsule(function(), b"tree_sitter.Language", None))


def nodes(tree: tree_sitter.Tree | tree_sitter.Node) -> Iterator[tree_sitter.Node]:
    """Yield every node of TREE, or under a node, named or not, in preorder."""
    cursor = tree.walk()
    while True:
        yield cursor.node
        if cursor.goto_first_child():
            continue
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return


class Measure(NamedTuple):
    """What a tree holds, as bench/run prints it."""

    clean: int
    loose: int
    rest: int
    structured: int
    partly: int
    opaque: int
    hash: str


def expression_kind(node: tree_sitter.Node) -> str:
    """Return how much of the `{{ }}` NODE is structure.

    Opaque: a rest alone; partly: structure, then a rest somewhere; else
    structured.
    """
    named = node.named_children
    if [child.type for child in named] == ["jinja_rest"]:
        return "opaque"
    stack = list(named)
    while stack:
        child = stack.pop()
        if child.type == "jinja_rest":
            return "partly"
        stack.extend(child.named_children)
    return "structured"


def measure(tree: tree_sitter.Tree) -> Measure:
    """Return what TREE holds: the counts of `{{ }}` are of clean trees only."""
    clean = not tree.root_node.has_error
    sums = {"loose": 0, "rest": 0, "structured": 0, "partly": 0, "opaque": 0}
    digest = hashlib.sha256()
    loose_end = -1  # where the outermost loose node seen ends
    expression_end = -1  # where the outermost `{{ }}` seen ends
    for node in nodes(tree):
        if not node.is_named:
            continue
        digest.update(f"{node.type} {node.start_byte} {node.end_byte};".encode())
        if node.type == "loose" and node.start_byte >= loose_end:
            loose_end = node.end_byte
            stray = node.parent.type not in KEEPS_LOOSE
            sums["loose"] += (node.end_byte - node.start_byte) * stray
        elif node.type == "jinja_rest" and node.start_byte < expression_end:
            sums["rest"] += node.end_byte - node.start_byte
        elif node.type == "jinja_expression":
            expression_end = max(expression_end, node.end_byte)
            sums[expression_kind(node)] += clean
    return Measure(int(clean), *sums.values(), digest.hexdigest()[:12])

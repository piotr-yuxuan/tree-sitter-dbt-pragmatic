#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Print the else view of a dbt file, as docs/else-view.md specifies it.

Usage: else_view.py FILE [--ranges | --blank]

Every block with an `{% else %}` shows its `else` branch: the bytes from
its opening tag's start to its `else` tag's end are cut. Offsets count
bytes from the start of the file; a range is [start, end), half open.

--ranges, the default, prints one line of JSON:

    {"size": N, "cuts": [[start, end], ...], "included": [[start, end], ...]}

cuts sorted and disjoint, a cut inside another left out; included the
rest of the file, empty ranges left out: a second parser's included
ranges. --blank prints the file with every byte of a cut but a newline
turned into a space, so that offsets, lines and columns stay.
"""

import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

# What opens Jinja's markup: a tag, `{%`, or a comment, `{#`.
OPENER = re.compile(rb"\{[%#]")
# A tag up to its word: `{%`, a trim mark, white space, letters and `_`.
HEAD = re.compile(rb"\{%[-+]?\s*([A-Za-z_]*)")
# After a tag's word: its closing mark or a Jinja string. A quote that no
# quote closes matches neither, a plain byte.
REST = re.compile(rb"%\}|'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"", re.DOTALL)
# The tag that ends `{% raw %}`, its text after the word in a group.
ENDRAW = re.compile(rb"\{%[-+]?\s*endraw(\s*[-+]?)%\}")
OPENS = {b"if", b"for"}
CLOSES = {b"endif", b"endfor"}
BRANCHES = {b"elif", b"else"}


class Tag(NamedTuple):
    """A tag: its word, possibly empty, its text after the word, its range."""

    word: bytes
    rest: bytes
    start: int
    end: int


class Block(NamedTuple):
    """An `if` or `for` block: its opening tag, its `elif` and `else` tags.

    END is its end tag's end, or the file's size when no tag closes it.
    """

    opening: Tag
    branches: list[Tag]
    end: int


def tags(data: bytes) -> list[Tag]:
    """Return the tags of DATA in order; none inside a comment or `raw`.

    What does not close, a tag, a comment or `raw`, runs to the end.
    """
    found: list[Tag] = []
    position = 0
    while opener := OPENER.search(data, position):
        if opener[0] == b"{#":
            close = data.find(b"#}", opener.end())
            position = len(data) if close < 0 else close + len(b"#}")
            continue
        head = HEAD.match(data, opener.start())
        rest_end = end = len(data)
        for mark in REST.finditer(data, head.end()):
            if mark[0] == b"%}":
                rest_end, end = mark.start(), mark.end()
                break
        found.append(Tag(head[1], data[head.end():rest_end], opener.start(), end))
        position = end
        if head[1] == b"raw":
            endraw = ENDRAW.search(data, end)
            if endraw:
                found.append(Tag(b"endraw", endraw[1], endraw.start(), endraw.end()))
            position = endraw.end() if endraw else len(data)
    return found


def blocks(found: list[Tag], size: int) -> list[Block]:
    """Return the blocks that the tags FOUND make, in the order they open.

    An end tag closes the innermost open block, `elif` and `else` belong to
    it; with no block open, they are ignored. SIZE closes what stays open.
    """
    open_blocks: list[Block] = []
    closed: list[Block] = []
    for tag in found:
        if tag.word in OPENS:
            open_blocks.append(Block(tag, [], size))
        elif tag.word in BRANCHES and open_blocks:
            open_blocks[-1].branches.append(tag)
        elif tag.word in CLOSES and open_blocks:
            closed.append(open_blocks.pop()._replace(end=tag.end))
    return sorted(closed + open_blocks, key=lambda block: block.opening.start)


def cuts(found: list[Block]) -> list[tuple[int, int]]:
    """Return the cuts of the blocks FOUND, sorted; one inside another left out.

    A block's cut runs from its opening tag's start to its first `else`
    tag's end. Two cuts are nested or apart, never overlapping.
    """
    out: list[tuple[int, int]] = []
    for block in found:
        else_tag = next((tag for tag in block.branches if tag.word == b"else"), None)
        if else_tag and not (out and block.opening.start < out[-1][1]):
            out.append((block.opening.start, else_tag.end))
    return out


def included(cut: list[tuple[int, int]], size: int) -> list[tuple[int, int]]:
    """Return the ranges of a file of SIZE bytes outside the sorted cuts CUT."""
    ranges = []
    start = 0
    for cut_start, cut_end in [*cut, (size, size)]:
        if cut_start > start:
            ranges.append((start, cut_start))
        start = cut_end
    return ranges


def blank(data: bytes, cut: list[tuple[int, int]]) -> bytes:
    """Return DATA with every byte of CUT but a newline turned into a space."""
    out = bytearray(data)
    for start, end in cut:
        out[start:end] = re.sub(rb"[^\n]", b" ", data[start:end])
    return bytes(out)


def main() -> int:
    """Print the view of the file named on the command line; return 0."""
    arguments = sys.argv[1:]
    if not arguments or arguments[1:] not in ([], ["--ranges"], ["--blank"]):
        sys.exit(__doc__)
    try:
        data = Path(arguments[0]).read_bytes()
    except OSError as error:
        message = f"{arguments[0]}: {error.strerror}"
        sys.exit(message)
    cut = cuts(blocks(tags(data), len(data)))
    if arguments[1:] == ["--blank"]:
        sys.stdout.buffer.write(blank(data, cut))
        return 0
    ranges = {"size": len(data), "cuts": cut, "included": included(cut, len(data))}
    sys.stdout.write(json.dumps(ranges) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

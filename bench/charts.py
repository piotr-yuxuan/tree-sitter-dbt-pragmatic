#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Draw bench/support's tables as one SVG chart per set of projects.

Usage: bench/charts FIGURES DIR

FIGURES is a Markdown file that holds bench/support's tables: its output,
or docs/how-to/reproduce-figures.md. Writes into DIR, per set, the chart
`support-SET.svg`, SET in kebab case: per family a panel, per unit a row of
bars, one per series, from 0 to 100%. The same input gives the same bytes.
"""

import itertools
import re
import sys
from pathlib import Path
from string import Template
from typing import NamedTuple
from xml.sax.saxutils import escape

# The series drawn, in the bars' order, by their columns' names: each its
# class, light and dark colour, the dataviz skill's categorical slots 1 to 3.
SERIES = {"as is": ("as-is", "#2a78d6", "#3987e5"),
          "plain": ("plain", "#eb6834", "#d95926"),
          "tree-sitter-sql": ("tree-sitter-sql", "#1baf7a", "#199e70")}
# Every class: what it paints, light and dark; the skill's reference tokens.
COLOURS = {"surface": ("fill", "#fcfcfb", "#1a1a19"),
           "ink": ("fill", "#0b0b0b", "#f0efec"),
           "ink2": ("fill", "#52514e", "#c3c2b7"),
           "muted": ("fill", "#898781", "#898781"),
           "grid": ("stroke", "#e1e0d9", "#2c2c2a"),
           "base": ("stroke", "#c3c2b7", "#383835"),
           **{c: ("fill", light, dark) for c, light, dark in SERIES.values()}}
# A heading of bench/support, then any blank lines, then its table.
TABLE = re.compile(r"^### (?P<set>.+), (?P<family>\S+) family\n(?:[ \t]*\n)*"
                   r"(?P<table>(?:\|.*(?:\n|$))+)", re.MULTILINE)
SPLIT = re.compile(r"\s*\|\s*")
# A cell of support.cell: read, its total when not Count's, and its share.
CELL = re.compile(r"[\d,]+(?: of [\d,]+)? \((?:(?P<share>\d+(?:\.\d)?)%|-)\)")
COUNT = re.compile(r"\d{1,3}(?:,\d{3})*")
# The geometry, in px: the width; the units' column, a panel's axis and the
# room past it for a label; a bar's thickness, the gap between a row's bars
# and the rows' pitch; the first row's top; below what length a bar's share
# is labelled, 5% of the axis, since the axis cannot give it.
WIDTH, GUTTER, AXIS, ROOM = 830, 64, 300, 83
BAR, GAP, ROW, TOP = 12, 2, 56, 96
SHORT = AXIS * 5 / 100
TICKS = (0, 25, 50, 75, 100)
STYLE = ("<style>text{font:12px system-ui,sans-serif}"
         ".title{font-size:14px;font-weight:600}.head{font-weight:600}"
         "line{stroke-width:1;shape-rendering:crispEdges}"
         + "".join(f".{c}{{{p}:{light}}}" for c, (p, light, _) in COLOURS.items())
         + "@media (prefers-color-scheme:dark){"
         + "".join(f".{c}{{{p}:{dark}}}" for c, (p, _, dark) in COLOURS.items())
         + "}</style>")
# The legend's swatches and names, each name's width taken as 7px a letter.
LEGEND = "".join(
    f'<rect class="{c}" x="{x}" y="40" width="{BAR}" height="{BAR}" rx="2"/>'
    f'<text class="ink2" x="{x + 18}" y="50">{s}</text>'
    for (s, (c, _, _)), x in zip(SERIES.items(), itertools.accumulate(
        (18 + 7 * len(s) + 24 for s in SERIES), initial=12), strict=False))
# A panel's baseline, gridlines and ticks, from the top of its first row to
# $bottom, its ticks' labels at $ticks.
AXES = Template("".join(
    f'<line class="{"grid" if t else "base"}" x1="{AXIS * t / 100:.1f}" '
    f'y1="{TOP - 6}" x2="{AXIS * t / 100:.1f}" y2="$bottom"/>'
    f'<text class="muted tick" x="{AXIS * t / 100:.1f}" y="$ticks" '
    f'text-anchor="middle">{t}%</text>' for t in TICKS))


class Table(NamedTuple):
    """A table of bench/support: its files' count; per unit, per series, a share.

    A share is a percentage, or None where no unit is present.
    """

    files: int
    shares: dict[str, dict[str, float | None]]


def table(markdown: str) -> Table:
    """Return the table that support.table printed as MARKDOWN.

    Its columns are found by their names. Raise ValueError when one of
    Unit, Count and the series is missing, when no row is Files, or when a
    series' cell is not support.cell's.
    """
    header, _, *body = (SPLIT.split(line.strip(" |"))
                        for line in markdown.strip().splitlines())
    columns = dict(zip(header, zip(*body, strict=True), strict=True))
    missing = sorted({"Unit", "Count", *SERIES} - columns.keys())
    if missing:
        message = f"no column {missing[0]}"
        raise ValueError(message)
    files = dict(zip(columns["Unit"], columns["Count"], strict=True)).get("Files", "")
    if not COUNT.fullmatch(files):
        message = "no Files row with a count"
        raise ValueError(message)
    shares: dict[str, dict[str, float | None]] = {u: {} for u in columns["Unit"]}
    for series in SERIES:
        for unit, text in zip(columns["Unit"], columns[series], strict=True):
            cell = CELL.fullmatch(text)
            if not cell:
                message = f"{unit}, {series}: {text!r} is not a cell of bench/support"
                raise ValueError(message)
            shares[unit][series] = float(cell["share"]) if cell["share"] else None
    return Table(int(files.replace(",", "")), shares)


def tables(text: str) -> dict[str, dict[str, Table]]:
    """Return bench/support's tables in TEXT, per set and family; stop on a wrong one.

    A set and family has one table; a set's tables have the same files' count
    and the same units, in the same order.
    """
    found: dict[str, dict[str, Table]] = {}
    for match in TABLE.finditer(text):
        where = f"{match['set']}, {match['family']} family"
        if match["family"] in found.get(match["set"], {}):
            sys.exit(f"{where}: a second table")
        try:
            found.setdefault(match["set"], {})[match["family"]] = table(match["table"])
        except ValueError as error:
            sys.exit(f"{where}: {error}")
    for name, families in found.items():
        if len({(t.files, tuple(t.shares)) for t in families.values()}) > 1:
            sys.exit(f"{name}: its tables' files or units differ")
    return found


def svg(name: str, families: dict[str, Table]) -> str:
    """Return the chart of set NAME: per family a panel, per unit a row of bars.

    A bar's length is its share of its panel's axis; its end at the tip is
    rounded by at most 4px. A bar of length 0 is not drawn. Each bar has a
    title, and a label when it is the first series' or shorter than SHORT.
    """
    first = next(iter(families.values()))
    bottom = TOP + (len(first.shares) - 1) * ROW + 3 * BAR + 2 * GAP + 6
    title = f"{name} projects, {first.files:,} files: the share of each unit read"
    desc = (f"Per family ({', '.join(families)}) and unit ({', '.join(first.shares)}),"
            f" the share that {', '.join(SERIES)} read. The tables are in"
            " docs/how-to/reproduce-figures.md.")
    out = [(f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
            f'height="{bottom + 30}" viewBox="0 0 {WIDTH} {bottom + 30}" role="img" '
            'aria-labelledby="title desc">'),
           (f'<title id="title">{escape(title)}</title>'
            f'<desc id="desc">{escape(desc)}</desc>'),
           STYLE, f'<rect class="surface" width="{WIDTH}" height="{bottom + 30}"/>',
           f'<text class="ink title" x="12" y="24">{escape(title)}</text>', LEGEND]
    out.extend(f'<text class="ink" x="{GUTTER - 8}" y="{TOP + r * ROW + 24}" '
               f'text-anchor="end">{escape(u)}</text>'
               for r, u in enumerate(first.shares))
    for p, (family, shown) in enumerate(families.items()):
        out.append(f'<g transform="translate({GUTTER + p * (AXIS + ROOM)},0)">'
                   f'<text class="ink head" x="0" y="{TOP - 14}">{escape(family)} '
                   f"family</text>{AXES.substitute(bottom=bottom, ticks=bottom + 16)}")
        for r, (unit, shares) in enumerate(shown.shares.items()):
            for b, (series, (kind, _, _)) in enumerate(SERIES.items()):
                share, y = shares[series], TOP + r * ROW + b * (BAR + GAP)
                length = AXIS * share / 100 if share else 0.0
                label = "none" if share is None else f"{share:.1f}%"
                out.append(f"<g><title>{escape(family)} family, {escape(unit)}, "
                           f"{series}: {label}</title>")
                if length:
                    tip = min(4.0, length)
                    out.append(f'<path class="{kind}" d="M0,{y:.1f}h{length - tip:.1f}'
                               f"a{tip:.1f},{tip:.1f} 0 0 1 {tip:.1f},{tip:.1f}"
                               f"v{BAR - 2 * tip:.1f}a{tip:.1f},{tip:.1f} 0 0 1 "
                               f'-{tip:.1f},{tip:.1f}h-{length - tip:.1f}z"/>')
                if b == 0 or length < SHORT:  # the story's bar, or one the axis loses
                    out.append(f'<text class="ink2 value" x="{length + 4:.1f}" '
                               f'y="{y + 10:.1f}">{label}</text>')
                out.append("</g>")
        out.append("</g>")
    return "\n".join([*out, "</svg>"]) + "\n"


def main() -> int:
    """Write the charts; return 0."""
    match sys.argv[1:]:
        case [figures, folder]:
            found = tables(Path(figures).read_text())
        case _:
            sys.exit(__doc__)
    if not found:
        sys.exit(f"{figures}: no table of bench/support")
    for name, families in found.items():
        path = Path(folder) / f"support-{'-'.join(name.lower().split())}.svg"
        path.write_text(svg(name, families))
    return 0


if __name__ == "__main__":
    sys.exit(main())

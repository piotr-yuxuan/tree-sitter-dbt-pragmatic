# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""bench/charts: bench/support's tables read back, and the charts drawn from them.

Run: python3 -I -m unittest discover -s bench -p 'test_*.py'

The expectations come from what the tables and the charts mean: a share is
the units read of those present, in percent; a bar's length is its share of
its panel's axis, the span of the ticks 0% and 100%.
"""

import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import charts
import support

SVG = "{http://www.w3.org/2000/svg}"
UNITS = tuple(support.ROWS)
# The share, in percent of the axis, under which every bar is labelled.
SHORT = 5
# Each series' colour, light and dark, in the bars' and the legend's order:
# plan 025's decision 4, the dataviz skill's categorical slots 1 to 3.
COLOURS = {"as is": ("#2a78d6", "#3987e5"), "plain": ("#eb6834", "#d95926"),
           "tree-sitter-sql": ("#1baf7a", "#199e70")}
# Per family: per column of support.table, per unit, the units read; then
# per unit, or per column and unit, the units present. Within a table no
# two shares of the series are equal, a share being exact to one decimal;
# standard's tree-sitter-sql reads no macro, its plain parser 0.3% of them,
# and plain's CTEs have a total of their own; Snowflake has no query.
FAMILIES = {
    "standard": (
        {"tree-sitter-sql": (160, 147, 0, 323, 393), "plain": (3310, 192, 3, 606, 406),
         "as is": (9950, 963, 858, 998, 984), "`fix`": (9960, 964, 862, 997, 985),
         "`fix --set-blocks`": (9940, 966, 863, 992, 986)},
        {"files": 10_000, "lines": 1_000, "macros": 1_000, "ctes": 1_000,
         "queries": 1_000, ("plain", "ctes"): 1_200}),
    "Snowflake": (
        {"tree-sitter-sql": (140, 145, 1, 321, 0), "plain": (3290, 190, 4, 605, 0),
         "as is": (9930, 961, 856, 996, 0), "`fix`": (9940, 962, 860, 995, 0),
         "`fix --set-blocks`": (9920, 964, 861, 990, 0)},
        {"files": 10_000, "lines": 1_000, "macros": 1_000, "ctes": 1_000,
         "queries": 0}),
}


def columns(read: dict, present: dict) -> dict[str, dict[str, tuple[int, int]]]:
    """Return support.table's input: per column, per unit, read and present."""
    return {c: {u: (n, present.get((c, u), present[u]))
                for u, n in zip(UNITS, ns, strict=True)} for c, ns in read.items()}


def shares(read: dict, present: dict) -> dict[str, dict[str, float | None]]:
    """Return per row, per series, the share read in percent; None if none present."""
    found = columns(read, present)
    return {support.ROWS[u]: {s: 100 * found[s][u][0] / found[s][u][1]
                              if found[s][u][1] else None for s in charts.SERIES}
            for u in UNITS}


DOCUMENT = "".join(f"### Tuned, {family} family\n\n{support.table(columns(*f))}\n"
                   for family, f in FAMILIES.items()) + "Prose, ignored.\n"


def label(share: float | None) -> str:
    """Return how a share is written: as in the tables, or none."""
    return "none" if share is None else f"{share:.1f}%"


def reach(d: str) -> tuple[float, float]:
    """Return the least and the greatest x of path D's points, at its commands' ends."""
    x, xs = 0.0, []
    for command, args in re.findall(r"([Mhvaz])([^MhvazZ]*)", d):
        numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", args)]
        moves = {"M": numbers[:1], "h": numbers[:1], "a": numbers[5:6]}.get(command)
        x = numbers[0] if command == "M" else x + sum(moves or [0.0])
        xs.append(x)
    return min(xs), max(xs)


def panels(svg: str) -> dict[str, tuple[dict[str, float], dict[str, ET.Element]]]:
    """Return per panel heading its ticks' x by text, and its bars by title."""
    found = {}
    for panel in ET.fromstring(svg).iter(f"{SVG}g"):
        heading = panel.find(f"{SVG}text[@class='ink head']")
        if heading is not None:
            ticks = {t.text: float(t.get("x", "nan")) for t in panel.iter(f"{SVG}text")
                     if "tick" in t.get("class", "")}
            bars = {g.findtext(f"{SVG}title"): g for g in panel.findall(f"{SVG}g")}
            found[heading.text] = (ticks, bars)
    return found


def bars() -> list[tuple[str, float | None, dict[str, float], ET.Element]]:
    """Return each bar of DOCUMENT's chart: series, share, panel's ticks, element."""
    drawn = panels(charts.svg("Tuned", charts.tables(DOCUMENT)["Tuned"]))
    return [(s, share, ticks, found[f"{family} family, {unit}, {s}: {label(share)}"])
            for family, f in FAMILIES.items()
            for ticks, found in [drawn[f"{family} family"]]
            for unit, row in shares(*f).items() for s, share in row.items()]


class Tables(unittest.TestCase):
    """bench/support's tables, read by bench/charts."""

    def test_reads_support_tables(self) -> None:
        """Per set and family, the files' count and each series' shares, by name."""
        found = charts.tables(DOCUMENT)
        self.assertEqual(list(found), ["Tuned"])
        self.assertEqual(list(found["Tuned"]), list(FAMILIES))
        for family, f in FAMILIES.items():
            self.assertEqual(found["Tuned"][family].files, 10_000)
            self.assertEqual(found["Tuned"][family].shares, shares(*f))
        markdown = support.table(columns(*FAMILIES["standard"]))
        reordered = "\n".join(
            f"| {' | '.join(reversed(line.strip(' |').split(' | ')))} |"
            for line in markdown.splitlines())
        self.assertEqual(charts.table(reordered), charts.table(markdown))

    def test_absent_unit_is_none(self) -> None:
        """A unit that no file holds, `0 (-)`, has no share in any series."""
        self.assertIn("0 (-)", DOCUMENT)
        found = charts.tables(DOCUMENT)["Tuned"]["Snowflake"]
        self.assertEqual(found.shares["Queries"], dict.fromkeys(charts.SERIES))

    def test_missing_series_fails(self) -> None:
        """A table without a series' column stops it, naming the series and table."""
        renamed = re.sub(r"\| plain( +)\|", r"| plane\1|", DOCUMENT, count=1)
        with self.assertRaises(SystemExit) as stop:
            charts.tables(renamed)
        self.assertIn("Tuned, standard family", str(stop.exception.code))
        self.assertIn("plain", str(stop.exception.code))

    def test_wrong_cell_or_units_fail(self) -> None:
        """A wrong cell, a set's differing units or files, or a table twice stop it."""
        no_share = DOCUMENT.replace("3,310 (33.1%)", "3,310 (33.1)")
        units = DOCUMENT.replace("| Lines ", "| Lanes ", 1)
        files = re.sub(r"\| Files( +)\| 10,000 ", r"| Files\1| 10,001 ", DOCUMENT,
                       count=1)
        twice = DOCUMENT.replace("Snowflake family", "standard family")
        for text, named in ((no_share, "Files, plain"), (units, "Tuned"),
                            (files, "Tuned"), (twice, "Tuned, standard family")):
            with self.subTest(named=named), self.assertRaises(SystemExit) as stop:
                charts.tables(text)
            self.assertIn(named, str(stop.exception.code))


class Svg(unittest.TestCase):
    """The chart of a set's tables."""

    def test_bar_length_is_share(self) -> None:
        """Each bar spans its share of its panel's axis, from the tick 0%."""
        for series, share, ticks, bar in bars():
            if share:
                with self.subTest(bar.findtext(f"{SVG}title")):
                    start, tip = reach(bar.find(f"{SVG}path").get("d"))
                    self.assertAlmostEqual(start, ticks["0%"], places=6)
                    axis = ticks["100%"] - ticks["0%"]
                    self.assertAlmostEqual((tip - start) / axis, share / 100, places=6,
                                           msg=series)

    def test_small_and_zero_bars(self) -> None:
        """A share of 0 or none draws no bar; a short bar's tip is rounded by it.

        The end at the baseline is square: the path leaves its start along
        the baseline's normal, a horizontal line, before any arc.
        """
        for _, share, ticks, bar in bars():
            path = bar.find(f"{SVG}path")
            with self.subTest(bar.findtext(f"{SVG}title")):
                if not share:
                    self.assertIsNone(path)
                    continue
                length = (ticks["100%"] - ticks["0%"]) * share / 100
                radius = float(re.search(r"a([\d.]+),", path.get("d"))[1])
                self.assertAlmostEqual(radius, min(4.0, length), places=6)
                self.assertRegex(path.get("d"), r"^M[\d.]+,[\d.]+h")

    def test_labels_as_is_and_short_bars(self) -> None:
        """An as is bar, or one under 5% of its axis, has its share at its tip."""
        for series, share, _, bar in bars():
            text = bar.find(f"{SVG}text")
            with self.subTest(bar.findtext(f"{SVG}title")):
                if series != "as is" and share is not None and share >= SHORT:
                    self.assertIsNone(text)
                    continue
                self.assertEqual(text.text, label(share))
                path = bar.find(f"{SVG}path")
                tip = reach(path.get("d"))[1] if path is not None else 0.0
                self.assertGreater(float(text.get("x")), tip)
                self.assertLessEqual(float(text.get("x")), tip + 8)

    def test_series_colours_and_legend(self) -> None:
        """Each bar, and the legend, wears its series' colours, in the series' order."""
        root = ET.fromstring(charts.svg("Tuned", charts.tables(DOCUMENT)["Tuned"]))
        light, _, dark = root.findtext(f"{SVG}style", "").partition(
            "@media (prefers-color-scheme:dark)")
        fills = [dict(re.findall(r"\.([\w-]+)\{fill:(#[0-9a-f]{6})\}", css))
                 for css in (light, dark)]
        rows: dict[str, list[tuple[float, int]]] = {}
        for series, share, _, bar in bars():
            if share:
                path = bar.find(f"{SVG}path")
                kind = path.get("class", "")
                self.assertEqual((fills[0][kind], fills[1][kind]), COLOURS[series])
                top = float(re.match(r"M[\d.]+,([\d.]+)", path.get("d", ""))[1])
                row = bar.findtext(f"{SVG}title", "").rpartition(", ")[0]
                rows.setdefault(row, []).append((top, list(COLOURS).index(series)))
        for row, placed in rows.items():
            order = [s for _, s in sorted(placed)]
            self.assertEqual(order, sorted(order), row)
        swatches = [r.get("class", "") for r in root.findall(f"{SVG}rect")][1:]
        names = [e.text for e in root.findall(f"{SVG}text[@class='ink2']")]
        self.assertEqual(names, list(COLOURS))
        self.assertEqual([(fills[0][s], fills[1][s]) for s in swatches],
                         list(COLOURS.values()))

    def test_well_formed_and_titled(self) -> None:
        """The chart is XML, titled with its set and files, and each bar titled."""
        root = ET.fromstring(charts.svg("Tuned", charts.tables(DOCUMENT)["Tuned"]))
        self.assertEqual(root.tag, f"{SVG}svg")
        named = {e.get("id"): e.text for e in root if e.get("id")}
        self.assertEqual(sorted(named), sorted(root.get("aria-labelledby").split()))
        self.assertIn("Tuned", named["title"])
        self.assertIn("10,000 files", named["title"])
        self.assertTrue(named["desc"])
        titles = [b.findtext(f"{SVG}title") for _, _, _, b in bars()]
        self.assertEqual(len(titles), len(FAMILIES) * len(UNITS) * len(charts.SERIES))
        self.assertEqual(len(set(titles)), len(titles))

    def test_same_input_same_bytes(self) -> None:
        """bench/charts draws the same bytes, under its set's name, each time."""
        with tempfile.TemporaryDirectory() as scratch:
            figures = Path(scratch) / "figures.md"
            figures.write_text(DOCUMENT)
            drawn = []
            for run in ("a", "b"):
                (Path(scratch) / run).mkdir()
                argv = ["charts", str(figures), str(Path(scratch) / run)]
                with mock.patch.object(sys, "argv", argv):
                    self.assertEqual(charts.main(), 0)
                drawn.append({p.name: p.read_bytes()
                              for p in (Path(scratch) / run).iterdir()})
        self.assertEqual(list(drawn[0]), ["support-tuned.svg"])
        self.assertEqual(drawn[0], drawn[1])

    def test_committed_charts_are_current(self) -> None:
        """The README's charts in docs/ are those that the how-to's tables draw."""
        docs = Path(__file__).resolve().parent.parent / "docs"
        with tempfile.TemporaryDirectory() as scratch:
            argv = ["charts", str(docs / "how-to" / "reproduce-figures.md"), scratch]
            with mock.patch.object(sys, "argv", argv):
                self.assertEqual(charts.main(), 0)
            drawn = {p.name: p.read_bytes() for p in Path(scratch).iterdir()}
        self.assertEqual(sorted(drawn), ["support-held-out.svg", "support-tuned.svg"])
        for name, data in drawn.items():
            self.assertEqual(data, (docs / name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main()

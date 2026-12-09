# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""The else view, as docs/else-view.md specifies it.

Run: python3 -I -m unittest discover -q -s else-view -t else-view
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import else_view

SCRIPT = Path(__file__).resolve().parent / "else_view.py"


def shown(text: str) -> str:
    """Return the text of TEXT's included ranges, joined as Jinja renders it."""
    data = text.encode()
    cut = else_view.cuts(else_view.blocks(else_view.tags(data), len(data)))
    return b"".join(data[s:e] for s, e in else_view.included(cut, len(data))).decode()


def blanked(text: str) -> str:
    """Return TEXT with its cuts blanked."""
    data = text.encode()
    cut = else_view.cuts(else_view.blocks(else_view.tags(data), len(data)))
    return else_view.blank(data, cut).decode()


class Cases(unittest.TestCase):
    """The cases the plan names, and the rules of the specification."""

    def test_no_block(self) -> None:
        """A file without blocks is shown whole."""
        self.assertEqual(shown("select 1 {{ ref('a') }}"), "select 1 {{ ref('a') }}")

    def test_else_shows_its_branch(self) -> None:
        """Opening tag to `else` tag left out; the end tag stays."""
        text = "a {% if x %}b{% else %}c{% endif %} d"
        self.assertEqual(shown(text), "a c{% endif %} d")

    def test_block_without_else_kept(self) -> None:
        """A block without `else` keeps its first branch, and all of it."""
        text = "a {% if x %}b{% elif y %}c{% endif %} d"
        self.assertEqual(shown(text), text)

    def test_elif_not_shown(self) -> None:
        """With `elif` and `else`, the `else` branch alone is shown."""
        text = "{% if x %}a{% elif y %}b{% elif z %}c{% else %}d{% endif %}"
        self.assertEqual(shown(text), "d{% endif %}")

    def test_for_else(self) -> None:
        """A `for` block with an `else` shows its `else` branch."""
        text = "{% for c in cs %}{{ c }},{% else %}*{% endfor %} from t"
        self.assertEqual(shown(text), "*{% endfor %} from t")

    def test_nested_in_first_branch(self) -> None:
        """A block inside a left-out range goes with it."""
        text = "{% if x %}{% if y %}a{% else %}b{% endif %}{% else %}c{% endif %}"
        self.assertEqual(shown(text), "c{% endif %}")

    def test_nested_in_else_branch(self) -> None:
        """A block with `else` inside a shown branch has its own cut."""
        text = "{% if x %}a{% else %}b{% if y %}c{% else %}d{% endif %}{% endif %}"
        self.assertEqual(shown(text), "bd{% endif %}{% endif %}")

    def test_nested_block_without_else(self) -> None:
        """A block without `else` inside a shown branch is kept whole."""
        text = "{% if x %}a{% else %}{% for c in cs %}{{ c }}{% endfor %}{% endif %}"
        self.assertEqual(shown(text), "{% for c in cs %}{{ c }}{% endfor %}{% endif %}")

    def test_sibling_cuts(self) -> None:
        """A cut after another, holding a nested block with `else`: two cuts."""
        first = "{% if a %}x{% else %}y{% endif %}"
        second = "{% if b %}{% if c %}p{% else %}q{% endif %}{% else %}r{% endif %}"
        data = (first + second).encode()
        cut = else_view.cuts(else_view.blocks(else_view.tags(data), len(data)))
        start = len(first)
        self.assertEqual(cut, [
            (0, len("{% if a %}x{% else %}")),
            (start, start + len(second) - len("r{% endif %}")),
        ])
        self.assertEqual(shown(first + second), "y{% endif %}r{% endif %}")

    def test_first_else_cuts(self) -> None:
        """A block's first `else` makes its cut."""
        text = "{% if x %}a{% else %}b{% else %}c{% endif %}"
        self.assertEqual(shown(text), "b{% else %}c{% endif %}")

    def test_either_end_tag_closes(self) -> None:
        """`endfor` closes an `if` block, as in the scanner."""
        text = "{% if x %}a{% else %}b{% endfor %}c"
        self.assertEqual(shown(text), "b{% endfor %}c")

    def test_trim_marks(self) -> None:
        """Trim marks belong to their tags, cut with them."""
        text = "a {%- if x -%} b {%+ else -%} c {%- endif %}"
        self.assertEqual(shown(text), "a  c {%- endif %}")

    def test_white_space_in_tags(self) -> None:
        """White space after `{%` is allowed, and none needed before `%}`."""
        text = "{%\n  if x\n%}a{%else%}b{%endif%}"
        self.assertEqual(shown(text), "b{%endif%}")

    def test_word_is_the_longest_run_of_letters(self) -> None:
        """`elsewhere` is not `else`; `if(x)` is `if`."""
        text = "{% if(x) %}a{% elsewhere %}b{% else %}c{% endif %}"
        self.assertEqual(shown(text), "c{% endif %}")

    def test_closing_mark_in_a_string(self) -> None:
        """A `%}` inside a Jinja string does not end the tag."""
        text = "{% if x %}a{% else '%}' %}b{% endif %}"
        self.assertEqual(shown(text), "b{% endif %}")

    def test_tag_in_a_string(self) -> None:
        """A tag inside a Jinja string in a tag is no tag."""
        text = '{% if x %}a{% set s = "%} {% else %}" %}b{% endif %}'
        self.assertEqual(shown(text), text)

    def test_escaped_quote_in_a_string(self) -> None:
        """A backslash escapes a quote inside a string."""
        text = "{% if x %}a{% else 'it\\'s %}' %}b{% endif %}"
        self.assertEqual(shown(text), "b{% endif %}")

    def test_unclosed_quote_is_plain(self) -> None:
        """A quote with no closing quote is a plain byte."""
        text = "{% if x %}a{% else it's %}b{% endif %}"
        self.assertEqual(shown(text), "b{% endif %}")

    def test_raw_hides_tags(self) -> None:
        """Nothing inside `raw` is a tag."""
        text = "{% raw %}{% if x %}a{% else %}b{% endif %}{% endraw %}"
        self.assertEqual(shown(text), text)

    def test_raw_inside_a_branch(self) -> None:
        """A raw block's text is no tag, even inside a block."""
        text = "{% if x %}{%- raw %}{% else %}{% endraw -%}{% else %}b{% endif %}"
        self.assertEqual(shown(text), "b{% endif %}")

    def test_comment_hides_tags(self) -> None:
        """Nothing inside `{# #}` is a tag."""
        text = "{% if x %}a{# {% else %} #}{% else %}b{% endif %}"
        self.assertEqual(shown(text), "b{% endif %}")

    def test_unclosed_comment_runs_to_the_end(self) -> None:
        """A comment not closed hides every tag after it."""
        text = "{% if x %}a{# {% else %}b{% endif %}"
        self.assertEqual(shown(text), text)

    def test_unclosed_block_closes_at_the_end(self) -> None:
        """A block not closed runs to the end of the file."""
        self.assertEqual(shown("a {% if x %}b{% else %}c"), "a c")

    def test_stray_tags_ignored(self) -> None:
        """An end tag or an `else` with no open block is ignored."""
        text = "a{% endif %}b{% else %}c"
        self.assertEqual(shown(text), text)

    def test_cut_joins_two_words(self) -> None:
        """Included ranges join across a cut; blanking leaves two words."""
        text = "col{% if x %}_a{% else %}_b{% endif %}"
        self.assertEqual(shown(text), "col_b{% endif %}")
        gap = " " * len("{% if x %}_a{% else %}")
        self.assertEqual(blanked(text), "col" + gap + "_b{% endif %}")

    def test_blank_keeps_newlines_and_offsets(self) -> None:
        """Blanking keeps every newline and every byte offset."""
        text = "{% if x %}\né\n{% else %}\nb\n{% endif %}"
        data = blanked(text).encode()
        self.assertEqual(len(data), len(text.encode()))
        self.assertEqual(data, b" " * 10 + b"\n  \n" + b" " * 10 + b"\nb\n{% endif %}")

    def test_offsets_are_bytes(self) -> None:
        """Offsets count bytes of UTF-8, not characters."""
        data = "é{% if x %}a{% else %}b{% endif %}".encode()
        cut = else_view.cuts(else_view.blocks(else_view.tags(data), len(data)))
        self.assertEqual(cut, [(2, 2 + len(b"{% if x %}a{% else %}"))])


class CommandLine(unittest.TestCase):
    """The script's output, read as a consumer would."""

    def run_script(self, text: bytes, *options: str) -> subprocess.CompletedProcess:
        """Run the script on a file holding TEXT, with OPTIONS."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "model.sql"
            path.write_bytes(text)
            command = [sys.executable, "-I", str(SCRIPT), str(path), *options]
            return subprocess.run(command, capture_output=True, check=False, timeout=60)

    def test_ranges(self) -> None:
        """--ranges, the default, prints the size, the cuts and the included ranges."""
        text = b"a {% if x %}b{% else %}c{% endif %}"
        for options in [(), ("--ranges",)]:
            result = self.run_script(text, *options)
            self.assertEqual(result.returncode, 0)
            cut_end = len(b"a {% if x %}b{% else %}")
            self.assertEqual(json.loads(result.stdout), {
                "size": len(text),
                "cuts": [[2, cut_end]],
                "included": [[0, 2], [cut_end, len(text)]],
            })

    def test_blank(self) -> None:
        """--blank prints the file, its cuts blanked."""
        result = self.run_script(b"{% if x %}\na{% else %}b{% endif %}", "--blank")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b" " * 10 + b"\n" + b" " * 11 + b"b{% endif %}")

    def test_bad_arguments(self) -> None:
        """An unknown option is refused with the usage."""
        result = self.run_script(b"", "--other")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Usage", result.stderr)

    def test_missing_file(self) -> None:
        """A file that cannot be read is an error, not a traceback."""
        command = [sys.executable, "-I", str(SCRIPT), "/nonexistent/model.sql"]
        result = subprocess.run(command, capture_output=True, check=False, timeout=60)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()

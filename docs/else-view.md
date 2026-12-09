# The else view

The parser reads the first branch of each `if` or `for` block: the scanner
skips every `{% elif %}` or `{% else %}` branch, up to the block's end tag,
as one `skipped_branch` extra. The else view gives the `else` branches
structure by a second parse of the same file with the same parser, in
which each block with an `else` shows its `else` branch.

The view is outside the grammar. `else-view/else_view.py`, which needs
nothing but Python's standard library, computes it and is authoritative.

## What the view leaves out

- For every block with an `{% else %}` tag, the view leaves out the bytes
  from the start of the block's opening tag to the end of its `else` tag:
  the opening tag, the first branch, any `elif` branches and the `else` tag.
  That range is a *cut*.
- Only that range: the block's end tag stays, an extra tag that the parser
  reads over as it reads any other tag.
- A block without `else` keeps all its bytes. The parser reads its first
  branch and skips its `elif` branches, as in the first parse.
- Nested blocks follow the same rule. A block inside a cut goes with it; a
  block with an `else` inside a shown `else` branch has its own cut.
- An `elif` branch is never shown.

`{% if a %}A{% elif b %}B{% else %}C{% endif %}` shows `C{% endif %}`;
`{% for c in cs %}{{ c }},{% else %}*{% endfor %}` shows `*{% endfor %}`.

## Tags

Tags are read by the scanner's rules, and by Jinja's where the scanner
does not yet know a construct:

- A tag is `{%`, an optional trim mark, `-` or `+`, white space, then its
  word, the longest run of ASCII letters and `_`, possibly empty; then
  everything up to the first `%}` outside a Jinja string.
- A Jinja string is `'...'` or `"..."`, a backslash escaping the byte after
  it. A quote that no quote closes is a plain byte.
- `if` and `for` open a block; `endif` and `endfor` close the innermost
  open block, either closing either, as in the scanner; `elif` and `else`
  belong to the innermost open block. An end tag, `elif` or `else` with no
  block open is ignored. A block's first `else` makes its cut.
- A comment, `{#` up to the first `#}`, holds no tag.
- After `{% raw %}`, nothing is a tag up to the next `endraw` tag, trim marks
  and white space allowed in it, as Jinja reads it.
- What does not close runs to the end of the file: a tag, a comment, a
  `raw` block, a block.

The scanner, as it stands, departs from these rules in two places. Inside
a branch that it skips, it knows no string, comment or `raw`: it reads
`{%` up to the first `%}`. And it reads tags only where the parser reads
Jinja, so not inside a SQL comment or a dollar-quoted string, where Jinja
still reads them.

## Output

Usage: `else_view.py FILE [--ranges | --blank]`. Offsets count bytes from
the start of the file, whatever its encoding; a range is `[start, end)`.

- `--ranges`, the default, prints one line of JSON:
  `{"size": N, "cuts": [[start, end], ...], "included": [[start, end], ...]}`.
  The cuts are sorted and disjoint, a cut inside another left out; the
  included ranges are the rest of the file, empty ranges left out.
- `--blank` prints the file with every byte of a cut but a newline turned
  into a space.

## Included ranges and blanking

The included ranges are the reference: given to a second parser, they join
the text on either side of a cut as Jinja renders it. Editors that hold
several parsers per buffer use them. A file whose cuts cover it whole has
no included range, which tree-sitter reads as the whole file; only a block
left open to the end of the file can do that.

Blanking keeps every offset, line and column, for tools that read a file
rather than ranges, ast-grep among them. It differs from the included
ranges only where two tokens meet across a cut:
`col{% if x %}_a{% else %}_b{% endif %}` renders `col_b`, one word, in the
included ranges, but blanks to `col`, spaces, then `_b`, two words.

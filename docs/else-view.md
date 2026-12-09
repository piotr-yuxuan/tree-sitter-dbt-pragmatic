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
- An expression, `{{ }}`, is not read: a `{%` or `{#` in a string there
  opens a tag or a comment, as in the scanner, though not in Jinja.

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

## The benchmark

`bench/else-view [PARSER [TSV [DIR]]]` prints `models P`, `macros P` and
`agree yes` or `agree no`, PARSER being `standard` by default.

### Recovered `else` lines

Counted as spike 5's `branches.py count` counted them, so that the figures
compare. The *regions* are those the scanner skips: from a block's first
`elif` or `else` tag, or from a loop's separator block's opening tag
(`{% if not loop.last %}` or `{% if not loop.first %}`, skipped whole), to
the block's end; outermost only. In a region, a branch runs from its tag's
line to the next tag's line, a line shared by two branches being the
first's; lines are counted by `\n` alone, as tree-sitter's rows are,
where spike 5 also counted a lone `\r`. The `else` lines are the lines of `else` branches. The parser
reads the blanked view; an `else` line is recovered when no ERROR, MISSING
or stray loose node covers it, stray as `bench/run` counts it: an outermost
`loose` node not a command's or a set operation's. P is the percentage of
the `else` lines recovered, for models and for macros. The plan wants at
least 89 and 76: spike 5 measured 89.7 and 76.9 on the same corpus.

### Agreement with the first parse

The regions, computed from the else view's tags, and the tags outside them,
are compared with the first parse of the original file, both ways: each
region is the range of a `skipped_branch` node and each such node's range a
region; each tag outside the regions is the range of a tag node
(`jinja_tag`, `jinja_block_tag` or a head's tag) and each such node's range
one of these tags; a `jinja_raw` node counts as its two tags, `{% raw %}`
and `{% endraw %}`. A file agrees when both hold.

A file is *outside the check* when its first parse has an error: there the
nodes are error recovery's, not the grammar's, and a tag may be read as
something else. `agree yes` means that every file inside the check agrees. A tag in a SQL
comment or a dollar-quoted string stays inside the check: Jinja renders it,
the first parse misses it, and the check reports it. The files outside the
check, and those that disagree, are listed on stderr, with the number of
files checked.

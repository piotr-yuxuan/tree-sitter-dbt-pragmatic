# conform

`conform/conform.py` reports the files of a dbt project that the grammar
cannot read, says which class of
[the tuning how-to](../how-to/tune-a-project.md) each belongs to, and fixes
the few that a text edit fixes without changing what dbt renders.

## Command line

```text
conform.py check [--family F] [--library-dir DIR] [--exclude GLOB]... PATH...
conform.py fix [--set-blocks] [--diff] [the same options] PATH...
conform.py rules
```

- `PATH`: a file, read whatever its folder, or a folder, walked for `.sql`
  files, `target/`, `dbt_packages/`, `logs/` and `.git/` left out.
- `--family standard|snowflake`: the project's family, `standard` by
  default; a file fails when this family cannot parse it.
- `--library-dir DIR`: the folder of `libtree-sitter-dbt-pragmatic.so` and
  `libtree-sitter-dbt-pragmatic-snowflake.so`, by default the checkout's
  `dist/VERSION/`, which `make dist` writes.
- `--exclude GLOB`, repeatable: leaves out a path that the pattern matches,
  as Python's `fnmatch` reads it, `*` crossing `/`.
- `--set-blocks`: `fix` also wraps a set block of text in `{% raw %}`.
- `--diff`: `fix` prints a unified diff of its edits and writes nothing.
- `rules` prints a line per rule, its id, class, severity and fix, apart
  by tabs.

`fix` refuses a path under `dbt_packages/`, which `dbt deps` rewrites.

## Output

One line per failing file, at its first error:

```text
PATH:LINE:COLUMN: SEVERITY: CLASS: NOTE; see "SECTION" in docs/how-to/tune-a-project.md [RULE]
```

LINE and COLUMN count from 1, COLUMN in characters, a tab counting one,
as flake8 and Ruff count them. SEVERITY is `note` or `warning`; SECTION
is the how-to's. Emacs's compilation mode, vim's quickfix, reviewdog's
`errorformat` and pre-commit read this format. `fix` first prints a line
per edit, at the edit's start:

```text
PATH:LINE:COLUMN: note: fixed: NOTE [RULE]
```

then what `check` prints of the files as written. With `--diff`, it prints
the diff alone.

## Exit status

| Status | When |
|---|---|
| 0 | no line is a warning: every file clean, or with a note |
| 1 | a line is a warning |
| 2 | a usage or environment error: a missing path or library, a `fix` under `dbt_packages/`; the message on standard error |

`fix` exits as `check` would on the files as written; with `--diff`, on
the files as they are.

## How a file is read

The first error is the first ERROR or MISSING node of the family's tree in
preorder, followed down to its first such descendant, as
`tree-sitter parse --cst` lists them. Its region is the units of that
node, each Jinja node a unit, and the first unit after it that renders.

Jinja's structure comes from Jinja2's parser, never from rendering, with
`do`, `loopcontrols`, and dbt's `test`, `materialization` and `snapshot`
blocks read as macros; the `if` and `for` blocks and the tags come from
[the else view](../else-view.md)'s scanner. Jinja2's nodes carry lines
only: one is joined to the grammar's node of its kind, `CondExpr` to
`jinja_conditional`, `If` to an `if` block, `AssignBlock` to a set
block's tag, by line, then by order on the line; a line where the two
counts differ joins nothing, and a rule that needs the join does not
match. Offsets and a condition's text come from the grammar; a string's
value is Jinja2's, decoded.

## Rules

Tried in this order, the first that matches deciding. A rule that reads a
file's folder reads its path within its project: from the nearest folder
above it that holds a `dbt_project.yml`, else the path as given.

| Rule | Class | Severity | Fix |
|---|---|---|---|
| `jinja-floor-division` | not to rewrite: grammar gap | note | no |
| `dialect-escape` | not benign | note | no |
| `statement` | not to rewrite | note | no |
| `grammar-gap` | not to rewrite | note | no |
| `fixture` | not to rewrite | note | no |
| `set-block-data` | benign, a workaround | note | with `--set-blocks`, no Jinja in it |
| `stray-closer` | benign | warning | yes |
| `bracket-in-string` | benign when paired, else benign or bug | warning | when paired |
| `bracket-in-else` | benign when paired, else benign or bug | warning | when paired, negating a `not` only |
| `unknown` | none of the above | warning | no |

- `jinja-floor-division`: with `--family snowflake` only, where the
  standard family reads the file, Jinja's `//` stands on or before the
  first error's last line: Snowflake's family reads it as a comment.
- `dialect-escape`: with `--family snowflake` only, where the standard
  family reads the file, a string of the standard family's tree on the
  first error's line holds a backslash, an escape to Snowflake's family.
- `statement`: walking back from the error through earlier siblings and
  parents, a command, as `copy`, `grant` or `merge`, comes before a
  boundary: `;`, or the tag of a set block, a macro, a call or a dbt block,
  or their end tags.
- `grammar-gap`: the region reads `fetch first` or `fetch next`,
  `connect by` or `start with`, `interval` followed by anything but a
  string, a number or `{{ }}`, or `model` followed by a quoted identifier;
  or the error's select clause starts `select top (`.
- `fixture`: the error is in a set block whose body the grammar reads as
  SQL, in a file whose path within its project has a `tests/` folder,
  and a call whose name holds `assert` takes the block's variable.
- `set-block-data`: the error is in a set block whose body the grammar
  does not read as SQL, whose text shows a YAML key, an apostrophe inside
  a word, or five words in a row of which at most half are SQL's.
- `stray-closer`: in a file whose path within its project starts with
  `macros/`, dbt's default macro path, a `}` of the region
  stands outside any macro or dbt block, by the tags before it.
- `bracket-in-string`: the error is a stray `)` or a MISSING one, and a
  `{{ 'a' if c }}` or `{{ 'a' if c else 'b' }}` of constant strings
  between the bracket's `(` and `)` holds in a value the bracket that the
  SQL lacks.
- `bracket-in-else`: the same error, and an `if` block with one `else`
  between the bracket's sides, whose `else` branch, read in the else view,
  holds the bracket that its first branch lacks.
- `unknown`: no rule matches; the how-to's Triage decides.

A bracket is paired, and benign, when its two sides render under the same
conditions: every `if` and `for` around each, and a string's own test; or
the same but for `loop.first` and `loop.last`, innermost, inside a
`for`. An `elif`
branch, a `for`'s `else`, or an `if` that Jinja2's tree and the tags do
not pair makes a side's conditions unknown. Otherwise its class is the
how-to's "benign or bug": render each branch.

## Fixes

`fix` edits a file at its first error, at most ten times, each edit by its
rule:

- `stray-closer`: the `}`, and a `%` right before it, deleted.
- `bracket-in-string`: `{{ 'a' if c }}` becomes `{% if c %}a{% endif %}`,
  and `{{ 'a' if c else 'b' }}` becomes `{% if c %}a{% else %}b{% endif %}`;
  where the bracket is in `'b'` and the test is `not d`, it becomes
  `{% if d %}b{% else %}a{% endif %}`. The values are written decoded; the
  expression's trim marks go on the outer tags.
- `bracket-in-else`: `{% if not c %}A{% else %}B{% endif %}` becomes
  `{% if c %}B{% else %}A{% endif %}`, each branch keeping the trim marks
  that touched it.
- `set-block-data`, with `--set-blocks` only: a body of text, without
  Jinja or a comment, is wrapped in `{% raw %}…{% endraw %}`, its outer
  white space left outside.

An edit is made only if Jinja2 reads the edited block as the same test and
branches: a value that Jinja2 would read as other than text, as one holding
`{{`, is refused, and so is a `not` that the condition does not start
with alone, as in `not a or b`. Then the guard: each family that read the
file clean still does, and the project's family's first error, if any,
starts at or after the edit's end; otherwise the edit is undone. An
unpaired bracket is never fixed: a fix would hide a bug from the parser.

The fixes render as the files they replace by construction; to see it on a
project, compile before and after as the how-to's
[Verify a rewrite](../how-to/tune-a-project.md#verify-a-rewrite) says.

## Figures

`bench/conform`, run by `make bench` on the corpus, compares each failing
file's rule and class with `bench/conform-rules.tsv` and counts the clean
files, as `bench/run` does, before and after `fix`; it fails on a verdict
of the corpus that the table does not hold, and reports the held-out set.
On the 23 pinned projects:

| Family | Right, of which unknown | Clean as is | After `fix` | After `fix --set-blocks` |
|---|---|---|---|---|
| standard | 36, 6 | 3,506 | 3,511 | 3,513 |
| snowflake | 52, 6 | 3,490 | 3,495 | 3,497 |

These files are the rules' training set: the rules were written from
them, so the figures show that the rules hold on them, not how precise
they are on other projects.

## Limits

- One line per file: the first error's. A file with two causes shows the
  second once the first is fixed.
- `macros/` is dbt's default macro path: in a project whose
  `macro-paths` name another folder, a stray closer is `unknown`.
- A Jinja2 node and the grammar's are joined by line: two nodes of a kind
  that nest on one line may be joined wrongly; a fix is then refused by
  Jinja2's reading of the edit.

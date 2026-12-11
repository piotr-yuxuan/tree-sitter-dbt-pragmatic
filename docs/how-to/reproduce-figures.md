# Reproduce the support figures

The support figures are [the tables below](#the-figures), which the
README draws as charts. They count, in the `.sql` files of two sets of
public dbt projects pinned at their commits, how many of five units each
grammar reads, and what share. They are those of the grammar of plan
020's merge and the `conform` of plan 022's; a later change of either
changes them, the README's charts, and its line that names these merges.

## Fetch, generate, count, draw

In `nix develop`, from the repository's root. In a checkout whose path
holds a space, run `export NIX_LDFLAGS="${NIX_LDFLAGS#-rpath $out/lib }"`
first: the shell's `-rpath` of its own output folder splits at the space.

1. Fetch each set's projects at their commits. `bench/fetch` shallow-clones
   each project into `DIR/OWNER__REPO` and checks out its commit; a project
   already at its commit is left as it is:

   ```bash
   bench/fetch ~/.cache/tree-sitter-dbt-pragmatic/corpus bench/corpus.tsv
   ```

   ```bash
   bench/fetch ~/.cache/tree-sitter-dbt-pragmatic/heldout bench/heldout.tsv
   ```

2. Fetch the external grammar, DerekStride/tree-sitter-sql, at the commit
   of its `gh-pages` branch that deploys release 0.3.13 with its generated
   `src/parser.c`, the one at which nvim-treesitter pins its `sql` parser:

   ```bash
   bench/fetch ~/.cache/tree-sitter-dbt-pragmatic/grammars bench/grammars.tsv
   ```

   `make fetch` runs the three commands of steps 1 and 2.

3. Generate the parsers:

   ```bash
   make generate
   ```

4. Count. `bench/support` builds the libraries it needs, then reads every
   file with every grammar, and the else view of each Jinja parser, four
   workers at a time, in about 15 seconds:

   ```bash
   bench/support ~/.cache/tree-sitter-dbt-pragmatic/corpus ~/.cache/tree-sitter-dbt-pragmatic/heldout ~/.cache/tree-sitter-dbt-pragmatic/grammars/DerekStride__tree-sitter-sql
   ```

   It prints the four tables below, and on standard error a line
   `unlexed: PATH` per file that Jinja2 cannot lex (none).

5. Draw the README's charts, once the tables below are those that step 4
   printed. `bench/charts` writes `docs/support-tuned.svg` and
   `docs/support-held-out.svg`:

   ```bash
   bench/charts docs/how-to/reproduce-figures.md docs
   ```

   `make figures` runs steps 4 and 5 as a check, as CI does on every push:
   it fails, naming the file, when the tables below are not those that
   `bench/support` prints, or when a chart is not the one that
   `bench/charts` draws from them.

## The figures

### Tuned, standard family

| Unit    | Count   | tree-sitter-sql | plain          | as is           | `fix`           | `fix --set-blocks` |
|---------|--------:|----------------:|---------------:|----------------:|----------------:|-------------------:|
| Files   | 2,616   | 41 (1.6%)       | 865 (33.1%)    | 2,602 (99.5%)   | 2,604 (99.5%)   | 2,605 (99.6%)      |
| Lines   | 126,237 | 18,567 (14.7%)  | 24,282 (19.2%) | 121,598 (96.3%) | 121,635 (96.4%) | 121,646 (96.4%)    |
| Macros  | 2,359   | 6 (0.3%)        | 9 (0.4%)       | 2,023 (85.8%)   | 2,034 (86.2%)   | 2,034 (86.2%)      |
| CTEs    | 4,413   | 1,424 (32.3%)   | 2,677 (60.7%)  | 4,408 (99.9%)   | 4,408 (99.9%)   | 4,408 (99.9%)      |
| Queries | 7,265   | 2,856 (39.3%)   | 2,950 (40.6%)  | 7,151 (98.4%)   | 7,151 (98.4%)   | 7,151 (98.4%)      |

### Tuned, Snowflake family

| Unit    | Count   | tree-sitter-sql | plain          | as is           | `fix`           | `fix --set-blocks` |
|---------|--------:|----------------:|---------------:|----------------:|----------------:|-------------------:|
| Files   | 2,616   | 41 (1.6%)       | 865 (33.1%)    | 2,602 (99.5%)   | 2,604 (99.5%)   | 2,605 (99.6%)      |
| Lines   | 126,237 | 18,567 (14.7%)  | 24,281 (19.2%) | 121,598 (96.3%) | 121,635 (96.4%) | 121,646 (96.4%)    |
| Macros  | 2,359   | 6 (0.3%)        | 9 (0.4%)       | 2,023 (85.8%)   | 2,034 (86.2%)   | 2,034 (86.2%)      |
| CTEs    | 4,413   | 1,424 (32.3%)   | 2,677 (60.7%)  | 4,408 (99.9%)   | 4,408 (99.9%)   | 4,408 (99.9%)      |
| Queries | 7,265   | 2,856 (39.3%)   | 2,950 (40.6%)  | 7,151 (98.4%)   | 7,151 (98.4%)   | 7,151 (98.4%)      |

### Held out, standard family

| Unit    | Count  | tree-sitter-sql | plain        | as is          | `fix`                  | `fix --set-blocks`     |
|---------|-------:|----------------:|-------------:|---------------:|-----------------------:|-----------------------:|
| Files   | 926    | 12 (1.3%)       | 289 (31.2%)  | 904 (97.6%)    | 907 (97.9%)            | 908 (98.1%)            |
| Lines   | 69,408 | 3,104 (4.5%)    | 4,782 (6.9%) | 62,760 (90.4%) | 62,771 (90.4%)         | 62,847 (90.5%)         |
| Macros  | 1,594  | 0 (0.0%)        | 10 (0.6%)    | 1,077 (67.6%)  | 1,077 (67.6%)          | 1,078 (67.6%)          |
| CTEs    | 1,827  | 167 (9.1%)      | 359 (19.6%)  | 1,789 (97.9%)  | 1,791 of 1,829 (97.9%) | 1,791 of 1,829 (97.9%) |
| Queries | 3,491  | 712 (20.4%)     | 647 (18.5%)  | 3,301 (94.6%)  | 3,303 (94.6%)          | 3,304 (94.6%)          |

### Held out, Snowflake family

| Unit    | Count  | tree-sitter-sql | plain        | as is          | `fix`                  | `fix --set-blocks`     |
|---------|-------:|----------------:|-------------:|---------------:|-----------------------:|-----------------------:|
| Files   | 926    | 12 (1.3%)       | 288 (31.1%)  | 888 (95.9%)    | 891 (96.2%)            | 892 (96.3%)            |
| Lines   | 69,408 | 3,104 (4.5%)    | 4,856 (7.0%) | 60,482 (87.1%) | 60,493 (87.2%)         | 60,569 (87.3%)         |
| Macros  | 1,594  | 0 (0.0%)        | 10 (0.6%)    | 1,054 (66.1%)  | 1,054 (66.1%)          | 1,055 (66.2%)          |
| CTEs    | 1,827  | 167 (9.1%)      | 360 (19.7%)  | 1,684 (92.2%)  | 1,686 of 1,829 (92.2%) | 1,686 of 1,829 (92.2%) |
| Queries | 3,491  | 712 (20.4%)     | 650 (18.6%)  | 3,186 (91.3%)  | 3,188 (91.3%)          | 3,189 (91.3%)          |

## The units

Each unit is found in the file whatever the grammar, so that every grammar
has the same denominator:

- *Files*: the `.sql` files of the set, as `bench/run` lists them.
- *Lines*: the lines, split at `\n`, that hold a byte other than ASCII
  white space, as `grep -c '[^[:space:]]'` counts them in the C locale.
- *Macros*: each `macro`, `test` or `materialization` block, of which dbt
  makes a macro, from its tag's start to the end of its closing tag;
  nested blocks each count.
- *CTEs*: each name that this regex, case-insensitive and multi-line,
  matches: a name followed by `as (`, after a line's start, `with`,
  `with recursive` or a comma, which takes `), name as (`.

  ```text
  (?:^[ \t]*+|\bwith(?:\s++recursive\b)?\s*+|,\s*+)([A-Za-z_]\w*+)\s++as\s*+\(
  ```

- *Queries*: each `select`, by `\bselect\b`, case-insensitive.

Macros, CTEs and queries are found in the text that Jinja leaves. Jinja2's
lexer gives the tokens, each located by its value, its indices mapped back
to the file's bytes (Jinja2 reads `\r\n` and `\r` as `\n`). Every byte of
a tag, a `{{ }}` or a comment is blanked, new lines kept; of `{% raw %}`,
the tags alone. SQL comments and strings stay in the text, so a unit there
is read by no grammar.

A *gap* is an ERROR or MISSING node and, in this repository's grammars, a
stray `loose` node (not a command's or a set operation's). The parser
skips each `else` or `elif` branch, a `skipped_branch`, unparsed; there,
the second reading of [the else view](../else-view.md) is counted
instead: its own gaps and skipped branches, and what it leaves out, from
a block's opening tag to its `else` tag, so an `elif` branch, are gaps.
A file is read when its first tree holds no ERROR or MISSING node; a line
or a macro when no gap touches it; a CTE when a `cte` is named where it
starts, and a query when its `select` opens a select clause, neither
under an ERROR, in the first tree or, in a skipped branch, the else
view's.

## The columns

- *tree-sitter-sql*: the external grammar, which reads Jinja as SQL. Its
  CTE is named by its first `identifier`, its query opened by
  `keyword_select` in `select`.
- *plain*: this repository's plain parser of the family, `plain/` or
  `snowflake-plain/`, which reads Jinja as SQL too.
- *as is*: the family's Jinja parser, on the files as they are, with
  the else view for the branches it skips.
- *`fix`* and *`fix --set-blocks`*: the same on each file as `conform`'s
  `fix` leaves it, with the family. `fix` turns strings into text, which
  can hold units: a cell whose total is not Count's says it, `N of M`.

## The sets

*Tuned*: the 15 projects that the grammar was developed on, listed with
their commits in `bench/corpus.tsv`.

*Held out*: the most-starred GitHub repositories of dbt Hub packages not in
the tuned set, not BigQuery-only, with at least 20 `.sql` files, as ranked
when chosen, each at its default branch's tip at the time. They have
since guided the grammar's fixes, so they are no longer unseen.

| Project | Commit |
|---|---|
| dbt-labs/dbt-utils | `769ef613b087cd1fa50c0039ca56b1fdabc68cfe` |
| Datavault-UK/automate-dv | `463b2f5eac88c47eb9b9c1682c748103b4d90e11` |
| EqualExperts/dbt-unit-testing | `fbfd8967ddd9b6c919e2ba487e9f37f75950c4e0` |
| dbt-labs/dbt-audit-helper | `71817f0a7fa3df9f63adb90db0cf28f7423f720b` |
| dbt-labs/dbt-external-tables | `e9be0139e9c2c10e3f8226e879dd54792716cf85` |
| calogica/dbt-date | `b79aaaea0420453b8a298520027c10ca5a3c5466` |
| ScalefreeCOM/datavault4dbt | `ce24288ad22c4289f1dbcfe3014cd36605827e68` |
| fivetran/dbt_ad_reporting | `7da04ec4caeb36e086194aa86a9c00c64a2a9d85` |

Left out by the rule: Velir/dbt-ga4 (BigQuery-only), tuva-health/tuva-core
(the tuned set's tuva, renamed) and metaplane/dbt-expectations (a fork of
the tuned set's calogica/dbt-expectations).

# tree-sitter-dbt-pragmatic

A tree-sitter grammar for 90%+ of the real-world dbt models that human analytics engineers actually write; for editing,
code intelligence (agents or syntax highlight), and `ast-grep`.

![tree-sitter-dbt-pragmatic: a dbt model and the syntax tree the grammar reads from it](./docs/social-media-preview.png)

- SQL woven with Jinja: tags, `{% … %}`, and comments, `{# … #}`, are read over without being parsed, and the parser
  reads the first branch of each `if` or `for` block;
- dbt's vocabulary inside `{{ }}` is structure: `ref`, `source`, `config`, `var`, `env_var`, `this`, `is_incremental`
  and macro calls, with Jinja's operators, filters and tests; what is left is opaque text, never an error;
- the heads of simple `{% set %}`, `{% if %}`, `{% for %}` and `{% do %}`
  tags, and the `{{ }}` of comments, are read too;
- an `else` branch is read in a second pass, the else view (`docs/else-view.md`).

![Emacs 31: a dbt model whose three CTEs are listed in a side window, one of them folded](./docs/emacs-screenshot.png)

Emacs 31 support with [`piotr-yuxuan/dbt-mode`](https://github.com/piotr-yuxuan/dbt-mode): the CTEs in a side window,
one folded, the CTE at point in the mode line, the `else` branch coloured by a second parse.

## For the 90%+

For the SQL and Jinja that most dbt projects write, not every corner of every dialect. Pragmatic means opinionated:

- **What projects write, not what the manuals allow.** The grammar is measured on 23 public dbt projects: a construct
  earns structure only when they use it.
- **Jinja is read over, not rendered.** What the grammar cannot read inside `{{ }}` or a tag is opaque text; dbt's own
  words are nodes.
- **One branch at a time.** The parser reads the first branch of each `if`, and the else view the `else`; rendering
  every combination is dbt's job.
- **Queries, not scripts.** CTEs, clauses, joins and expressions are structure; `merge`, `copy`, `grant` and the other
  statements are their keyword and loose text, in which a clause word still opens a clause.
- **Flat clauses.** No statement node: a CTE or a subquery bounds a query, which is enough for an editor and for
  ast-grep rules of one clause.

## Dialect families

Dialects differ, for this grammar, in three lexical rules. Each combination that a dialect with a dbt adapter makes is a
family; one without a parser is named after its main dialect.

| Family      | Supported | `\` in `'…'` | `//`        | `/* */` nests | Dialects                      |
|-------------|-----------|--------------|-------------|---------------|-------------------------------|
| `standard`  | ✅        | ordinary     | an operator | yes           | PostgreSQL, DuckDB, T-SQL     |
| Oracle      | ❌        | ordinary     | an operator | no            | Oracle, Trino, Athena, Exasol |
| `snowflake` | ✅        | escapes      | a comment   | no            | Snowflake                     |
| ClickHouse  | ❌        | escapes      | a comment   | yes           | ClickHouse                    |
| BigQuery    | ❌        | escapes      | an operator | no            | BigQuery, MySQL               |
| Databricks  | ❌        | escapes      | an operator | yes           | Databricks, Spark             |

`standard` reads the Oracle family but for nested comments, which none of the pinned projects writes, and `snowflake`
reads ClickHouse but for nesting and its `#` comments, which BigQuery and MySQL take too. Redshift probably escapes with
`\` as well. No dialect reads `\` as ordinary and `//` as a comment.

## Parsers

| Parser                          | Folder             | For                            |
|---------------------------------|--------------------|--------------------------------|
| `dbt_pragmatic`                 | `standard/`        | dbt's SQL, standard family     |
| `dbt_pragmatic_snowflake`       | `snowflake/`       | dbt's SQL, Snowflake family    |
| `dbt_pragmatic_plain`           | `plain/`           | compiled SQL, standard family  |
| `dbt_pragmatic_snowflake_plain` | `snowflake-plain/` | compiled SQL, Snowflake family |

Each supported dialect family has a parser for a project's files, Jinja and all, and a plain one for the SQL that dbt
compiles.

## Support

How many of five units each grammar reads in the pinned projects, and their share. Every figure comes from one command,
`bench/support`, on pinned inputs.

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

- *Files*: the `.sql` files; read when the tree holds no ERROR or MISSING node.
- *Lines*: the lines that hold more than white space; read when no error or stray text touches them, in the first
  parse or, in an `else` branch that it skips, in the else view's. An `elif` branch, which neither shows, is unread.
- *Macros*: the `macro`, `test` and `materialization` blocks; read, as lines are, whole.
- *CTEs*: each `name as (` after `with`, a comma or a line's start, outside Jinja; read when a CTE is named there.
- *Queries*: each `select` outside Jinja; read when it opens a select clause.
- *tree-sitter-sql*: [DerekStride/tree-sitter-sql](https://github.com/DerekStride/tree-sitter-sql) 0.3.13, the SQL
  grammar of nvim-treesitter, which reads Jinja as SQL.
- *plain*: this repository's plain parser of the family, which reads Jinja as SQL too.
- *as is*: the family's Jinja parser on the files as they are, the else view reading the `else` branches that it
  skips.
- *`fix`*: the same after [conform](docs/reference/conform.md)'s `fix`; a total that is not Count's is given.
- *`fix --set-blocks`*: the same after `fix --set-blocks`.

*Tuned*: the 15 projects the grammar was developed on, 2,616 files.

*Held out*: 8 dbt Hub packages outside them, the most-starred by the rule that the how-to gives, 926 files. Both sets
are pinned at their commits, in `bench/corpus.tsv` and `bench/heldout.tsv`. The held-out set has since guided the
grammar's fixes, so it is no longer unseen. [Reproduce the figures](docs/how-to/reproduce-figures.md).

The figures are those of the grammar of plan 020's merge and the `conform` of plan 022's.

## Documentation

The documentation follows [Diátaxis](https://diataxis.fr/).

- [Install the parsers](docs/how-to/install.md): Emacs and ast-grep.
- [Reproduce the support figures](docs/how-to/reproduce-figures.md).
- [Tune a project for the grammar](docs/how-to/tune-a-project.md): what
  to rewrite, what to leave.
- [conform](docs/reference/conform.md): a linter that does the tuning's
  triage and its mechanical rewrites, for editors and pre-commit.
- [The else view](docs/else-view.md): a second parse of `else` branches.
- [Limitations](docs/reference/limitations.md) and the
  [release](docs/reference/release.md).
- [Table size and structured extras](docs/explanation/table-size.md).

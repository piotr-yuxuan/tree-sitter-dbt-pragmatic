# tree-sitter-dbt-pragmatic

![tree-sitter-dbt-pragmatic: a dbt model and the syntax tree the grammar reads from it](./docs/social-media-preview.png)

A tree-sitter grammar of the SQL and Jinja that people write in a dbt
project, for editing and for ast-grep:

- SQL woven with Jinja: tags, `{% … %}`, and comments, `{# … #}`, are read
  over without being parsed, and the parser reads the first branch of each
  `if` or `for` block;
- dbt's vocabulary inside `{{ }}` is structure: `ref`, `source`, `config`,
  `var`, `env_var`, `this`, `is_incremental` and macro calls, with Jinja's
  operators, filters and tests; what is left is opaque text, never an error;
- the heads of simple `{% set %}`, `{% if %}`, `{% for %}` and `{% do %}`
  tags, and the `{{ }}` of comments, are read too;
- an `else` branch is read in a second pass, the else view
  (`docs/else-view.md`).

## For the 99%

For the SQL and Jinja that most dbt projects write, not every corner of
every dialect. Pragmatic means opinionated:

- **What projects write, not what the manuals allow.** The grammar is
  measured on 23 public dbt projects: a construct earns structure only
  when they use it.
- **Jinja is read over, not rendered.** What the grammar cannot read
  inside `{{ }}` or a tag is opaque text; dbt's own words are nodes.
- **One branch at a time.** The parser reads the first branch of each
  `if`, and the else view the `else`; rendering every combination is
  dbt's job.
- **Queries, not scripts.** CTEs, clauses, joins and expressions are
  structure; `merge`, `copy`, `grant` and the other statements are their
  keyword and loose text, in which a clause word still opens a clause.
- **Flat clauses.** No statement node: a CTE or a subquery bounds a
  query, which is enough for an editor and for ast-grep rules of one
  clause.

## Dialect families

The families differ in three lexical rules only:

| Family | `\` in `'…'` | `//` | `/* */` nests | Like, by `\` and `//` |
|---|---|---|---|---|
| `standard` | ordinary | an operator | yes | PostgreSQL, DuckDB, Trino, T-SQL, Oracle |
| `snowflake` | escapes | a comment | no | Snowflake, ClickHouse |

BigQuery, Databricks and MySQL escape with a backslash but have no `//`
comment, so no family matches them yet.

## Parsers

| Parser                          | Folder             | For                           |
|---------------------------------|--------------------|-------------------------------|
| `dbt_pragmatic`                 | `standard/`        | dbt's SQL, standard family    |
| `dbt_pragmatic_snowflake`       | `snowflake/`       | dbt's SQL, Snowflake family   |
| `dbt_pragmatic_plain`           | `plain/`           | compiled SQL, standard family |
| `dbt_pragmatic_snowflake_plain` | `snowflake-plain/` | compiled SQL, Snowflake family |

Each family has a parser for a project's files, Jinja and all, and a
plain one for the SQL that dbt compiles.

## Support

The share of files that parse with no error, at plan 020's merge; a
macro is a file under `macros/`:

| Family | Tuned: macros | Tuned: other files | Held out: macros | Held out: other files |
|---|---|---|---|---|
| `standard` | 99.2% | 99.6% | 96.7% | 100.0% |
| `snowflake` | 99.2% | 99.6% | 94.4% | 100.0% |

*Tuned*: the 15 projects the grammar was developed on, 2,616 files.
*Held out*: 8 dbt Hub packages outside them, the most-starred by the rule
that the how-to gives, 926 files. Both sets are pinned at their commits,
in `bench/corpus.tsv` and `bench/heldout.tsv`. The held-out set has since
guided the grammar's fixes, so it is no longer unseen.
[Reproduce the figures](docs/how-to/reproduce-figures.md).

## In Emacs

![Emacs 31: a dbt model whose three CTEs are listed in a side window, one of them folded](./docs/emacs-screenshot.png)

Emacs 31 with a prototype mode over dbt-mode, not shipped yet: the CTEs
in a side window, one folded, the CTE at point in the mode line, the
`else` branch coloured by a second parse.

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

## Building

In `nix develop`:

```bash
make check
```

`make dist` writes the libraries; `make bench` measures the grammar on a
corpus of public dbt projects that `bench/fetch` clones.

## Licence

European Union Public Licence 1.2 (`LICENSE`) or GNU General Public
License 3.0 or later (`COPYING`).

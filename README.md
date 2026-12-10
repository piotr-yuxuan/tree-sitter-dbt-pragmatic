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

What share of five units each grammar reads in the pinned projects: a chart per set of projects, a panel per dialect
family. Every figure comes from one command, `bench/support`, on pinned inputs, and `bench/charts` draws the charts
from [the how-to's tables](docs/how-to/reproduce-figures.md#the-figures), which give the counts.

![Tuned projects: per dialect family, bars of the share of files, lines, macros, CTEs and queries that as is, plain and tree-sitter-sql read](./docs/support-tuned.svg)

![Held out projects: per dialect family, bars of the share of files, lines, macros, CTEs and queries that as is, plain and tree-sitter-sql read](./docs/support-held-out.svg)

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

On the files as [conform](docs/reference/conform.md)'s `fix` or `fix --set-blocks` leaves them, the Jinja parser reads
a few more units than *as is*; the how-to's tables give how many.

*Tuned*: the 15 projects the grammar was developed on, 2,616 files.

*Held out*: 8 dbt Hub packages outside them, the most-starred by the rule that the how-to gives, 926 files. Both sets
are pinned at their commits, in `bench/corpus.tsv` and `bench/heldout.tsv`. The held-out set has since guided the
grammar's fixes, so it is no longer unseen. [Reproduce the figures](docs/how-to/reproduce-figures.md).

The figures are those of the grammar of plan 020's merge and the `conform` of plan 022's.

## Documentation

The documentation follows [Diátaxis](https://diataxis.fr/).

- [Install the parsers](docs/how-to/install.md): the libraries, and Emacs.
- [Reproduce the support figures](docs/how-to/reproduce-figures.md).
- [Tune a project for the grammar](docs/how-to/tune-a-project.md): what
  to rewrite, what to leave.
- [Use the grammar from an agent](docs/how-to/use-from-an-agent.md): ast-grep's
  set-up, the pitfalls of its rules, and tested recipes.
- [conform](docs/reference/conform.md): a linter that does the tuning's
  triage and its mechanical rewrites, for editors and pre-commit.
- [The else view](docs/else-view.md): a second parse of `else` branches.
- [Limitations](docs/reference/limitations.md) and the
  [release](docs/reference/release.md).
- [Table size and structured extras](docs/explanation/table-size.md).

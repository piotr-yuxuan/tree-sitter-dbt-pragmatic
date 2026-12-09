# tree-sitter-dbt-pragmatic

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

## Parsers

| Parser                          | Folder             | For                           |
|---------------------------------|--------------------|-------------------------------|
| `dbt_pragmatic`                 | `standard/`        | dbt's SQL, standard family    |
| `dbt_pragmatic_snowflake`       | `snowflake/`       | dbt's SQL, Snowflake family   |
| `dbt_pragmatic_plain`           | `plain/`           | compiled SQL, standard family |
| `dbt_pragmatic_snowflake_plain` | `snowflake-plain/` | compiled SQL, Snowflake family |

The families differ in lexical clashes only: in Snowflake, a backslash
escapes a quote in a string, `//` opens a comment, and block comments do
not nest.

## Documentation

- [Install the parsers](docs/how-to/install.md): Emacs and ast-grep.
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

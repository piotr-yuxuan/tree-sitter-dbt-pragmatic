# tree-sitter-dbt-pragmatic

A tree-sitter grammar of the SQL and Jinja that people write in a dbt
project, for editing and for ast-grep:

- SQL woven with Jinja: tags, `{% … %}`, and comments, `{# … #}`, are read
  over without being parsed, and the parser reads the first branch of each
  `if` or `for` block;
- dbt's vocabulary inside `{{ }}` is structure: `ref`, `source`, `config`,
  `var`, `env_var`, `this`, `is_incremental` and macro calls; the rest of
  Jinja is accepted as opaque text, never an error.

## Parsers

| Parser                    | Folder       | For                                  |
|---------------------------|--------------|--------------------------------------|
| `dbt_pragmatic`           | `standard/`  | dbt's SQL, standard family           |
| `dbt_pragmatic_snowflake` | `snowflake/` | dbt's SQL, Snowflake family          |

The families differ in lexical clashes only: in Snowflake, a backslash
escapes a quote in a string and `//` opens a comment.

## Building

In `nix develop`:

```bash
make check
```

## Licence

European Union Public Licence 1.2 (`LICENSE`) or GNU General Public
License 3.0 or later (`COPYING`).

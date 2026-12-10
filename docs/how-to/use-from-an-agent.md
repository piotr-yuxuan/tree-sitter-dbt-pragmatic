# Use the grammar from an agent

How an agent, or a person, queries and rewrites a dbt project with
ast-grep and this grammar: the set-up, and the pitfalls of patterns.

## Set up

ast-grep takes a parser as a custom language in `sgconfig.yml`. Its name
is a file type, which must be letters and digits: `dbt_pragmatic` makes
ast-grep fail with "file pattern must compile". The metavariable's `$`
starts a parameter in SQL, so `expandoChar` replaces it with `µ`, a letter
in both SQL's and Jinja's identifiers:

```yaml
customLanguages:
  dbtpragmatic:
    libraryPath: /path/to/dist/0.1.0/libtree-sitter-dbt-pragmatic.so
    extensions: [sql]
    languageSymbol: tree_sitter_dbt_pragmatic
    expandoChar: µ
```

ast-grep 0.51 loads a custom language only with `--custom-languages
allow`:

```bash
ast-grep run --custom-languages allow --lang dbtpragmatic --pattern "{{ ref(\$A) }}" models/
```

## Pitfalls

That pattern matches `ref` alone. A package's `{{ dbt_unit_testing.ref('m') }}`
and `builtins.ref('m')` are `dbt_ref` nodes too, with the name before the `.`
in their text: a rule of `kind: dbt_ref` matches all three
(`docs/reference/limitations.md`, Jinja's expressions).

- **Across clauses.** Clauses are flat, with no statement node:
  `select * from $T` is two nodes, which ast-grep rejects as a pattern.
  Match one clause, or use a rule's `inside` or `has`
  (`docs/reference/limitations.md`, Statements).
- **An expression alone.** `cast($A as $T)` alone parses as loose text, not
  an expression. Give the pattern a context and select the node:
  `{context: "select cast($A as $T)", selector: cast_expression}`.
- **A trailing `$$$` after a comma.** ast-grep matches no comma to nothing:
  `config(materialized=$M, $$$)` needs a second argument.
- **Inside an opaque tag.** A tag that the whitelist does not read, a
  dict's value or a `{% call %}`, is one `jinja_tag` with no children.
- **In an `else` branch.** The parser skips it; run the pattern on the
  else view instead, `else-view/else_view.py FILE --blank`
  (`docs/else-view.md`).

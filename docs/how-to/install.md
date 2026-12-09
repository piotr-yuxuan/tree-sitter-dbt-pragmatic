# Install the parsers

`make dist`, in `nix develop`, writes the release into `dist/VERSION/`:
per parser, its library `libtree-sitter-NAME.so` and its sources
`tree-sitter-NAME-src.tar.gz`, `src/` at their root. NAME is
`dbt-pragmatic`, `dbt-pragmatic-snowflake`, `dbt-pragmatic-plain` or
`dbt-pragmatic-snowflake-plain`. The Jinja parsers read a dbt project's
files; the plain ones, the SQL that dbt compiles.

To build a library elsewhere, from a tarball:

```bash
cc -shared -fPIC -O2 -I src src/parser.c src/scanner.c -o libtree-sitter-dbt-pragmatic.so
```

## Emacs

Emacs 29 or later finds a language's library by the language's symbol:
`dbt-pragmatic` loads `libtree-sitter-dbt-pragmatic.so` and calls
`tree_sitter_dbt_pragmatic`, a `-` read as `_`. Put the libraries in a
folder of `treesit-extra-load-path`, or in `~/.emacs.d/tree-sitter/`:

```elisp
(add-to-list 'treesit-extra-load-path "/path/to/dist/0.1.0/")
(treesit-language-available-p 'dbt-pragmatic) ; t
```

dbt-mode does not use the grammar yet; a later plan of dbt-mode does.

## ast-grep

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

That pattern matches `ref` alone. A package's `{{ dbt_unit_testing.ref('m') }}`
and `builtins.ref('m')` are `dbt_ref` nodes too, with the name before the `.`
in their text: a rule of `kind: dbt_ref` matches all three
(`docs/reference/limitations.md`, Jinja's expressions).

`tests/ast-grep/patterns.yml` holds working patterns with their matches.

### Patterns that cannot work

- **Across clauses.** Clauses are flat, with no statement node:
  `select * from $T` is two nodes and matches nothing. Match one clause, or
  use a rule's `inside` or `has` (`docs/reference/limitations.md`,
  Statements).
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

## Queries

`queries/sql/highlights.scm` names SQL's nodes; `queries/jinja/` adds
Jinja's and dbt's nodes, and `refs.scm`, every `ref` and `source`. The
captures are nvim-treesitter's names: a Jinja parser reads both
highlights files, a plain one the first.

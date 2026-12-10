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

ast-grep loads the libraries as custom languages. [Use the grammar from
an agent](use-from-an-agent.md) gives the configuration, the commands,
the pitfalls of patterns and tested recipes, for agents and people alike.

## Queries

`queries/sql/highlights.scm` names SQL's nodes; `queries/jinja/` adds
Jinja's and dbt's nodes, and `refs.scm`, every `ref` and `source`. The
captures are nvim-treesitter's names: a Jinja parser reads both
highlights files, a plain one the first.

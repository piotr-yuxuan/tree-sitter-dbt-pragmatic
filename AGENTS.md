# Working in this repository

This repository holds `tree-sitter-dbt-pragmatic`, a tree-sitter grammar of
the SQL and Jinja that people write in dbt projects, for editors and for
ast-grep. `README.md` and `docs/` describe it for users. It is local: there
is no remote, and nothing is pushed.

## Workflow

Every change follows the skill `workflow:plans`; load it before the first
edit. In this repository: plans are `docs/work/plans/NNN-slug.md`, not
tracked (plan 019, the first, lives in dbt-mode's `docs/work/`); the check
is `make check`, run in `nix develop`, and `make bench` before a merge that
changes a tree. At most four test workers, and one test suite at a time.

## Layout

```
common/grammar.js     the grammar, a function of the options family, jinja and heads
common/scanner.h      the external scanner, included by each parser's src/scanner.c
standard/ snowflake/  one folder per parser: grammar.js passes the options; test/ links the cases it runs
test/corpus/          the cases, shared: sql, dbt-layer, and one file per family or feature
tree-sitter.json      the parsers, their names and the version
flake.nix             the development shell: tree-sitter 0.27.1, Node, a C compiler, Python, ast-grep, Emacs, lizard
```

Generated sources (`*/src/parser.c`, `grammar.json`, `node-types.json`,
`tree_sitter/`) are not tracked: `make generate` writes them. A case is
never rewritten by `tree-sitter test --update`: its tree is written from
what the grammar should give, before the change that gives it.

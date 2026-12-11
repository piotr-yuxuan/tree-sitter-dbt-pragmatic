# Working in this repository

This repository holds `tree-sitter-dbt-pragmatic`, a tree-sitter grammar of
the SQL and Jinja that people write in dbt projects, for editors and for
ast-grep. `README.md` and `docs/` describe it for users. It is published at
github.com/piotr-yuxuan/tree-sitter-dbt-pragmatic, where CI and CD run;
the user alone pushes.

## Workflow

Every change follows the skill `workflow:plans`; load it before the first
edit. In this repository: plans are `docs/work/plans/NNN-slug.md`, not
tracked (plan 019, the first, lives in dbt-mode's `docs/work/`); the check
is `make check`, run in `nix develop`, and `make bench` (`make bench-public`
without the first lists), `make dist` and `tests/ast-grep/run` before a
merge that changes a tree. At most four test workers, and one test suite
at a time.

## Layout

```
common/grammar.js     the grammar, a function of the options family, jinja and heads
common/scanner.h      the external scanner, included by each parser's src/scanner.c with its switches
standard/ snowflake/  the Jinja parsers; plain/ snowflake-plain/ the plain ones, for compiled SQL
                      each: grammar.js passes the options; test/ links the cases it runs; tree-sitter.json
test/corpus/          the cases, shared; test/highlight/ the highlight tests; test/fixtures/ dbt-mode's shop
queries/              highlights by nvim-treesitter's names: sql/ for every parser, jinja/ adds Jinja's and refs.scm
bench/                the benchmark on the pinned corpus: run, compare, baseline/, gates, refs, edits, ...
else-view/            the else view, a second parse of else branches (docs/else-view.md)
conform/              conform.py, the linter of docs/reference/conform.md, and its tests
ci/                   release.py, the version that CD releases, and its tests
.github/workflows/    CI (make check, the public benchmark, the figures) and CD (the release), Linux and macOS
tests/                Emacs's and ast-grep's loading tests, refs.scm on the fixtures
docs/                 how-to, reference and explanation
tree-sitter.json      the parsers, their names and the version
flake.nix             the development shell: tree-sitter 0.27.1, Node, a C compiler, Python, ast-grep, Emacs, lizard,
                      actionlint
```

Generated sources (`*/src/parser.c`, `grammar.json`, `node-types.json`,
`tree_sitter/`) are not tracked: `make generate` writes them. A case is
never rewritten by `tree-sitter test --update`: its tree is written from
what the grammar should give, before the change that gives it.

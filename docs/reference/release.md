# Release

The version is `metadata.version` in `tree-sitter.json`, and each folder's
`tree-sitter.json` repeats it. The repository is local: a release is a
tag on `main` and the files `make dist` writes; nothing is published.

1. In `nix develop`, with `DBT_PRAGMATIC_CORPUS` and
   `DBT_PRAGMATIC_FIRST_LISTS` set: `make check`, then `make bench`.
2. `make dist` writes `dist/VERSION/`: per parser, its library and its
   sources' tarball, `src/` at its root and no symbolic link.
3. On the user's word, an annotated tag on the merge commit:

   ```bash
   git tag -a v0.1.0 -m "tree-sitter-dbt-pragmatic 0.1.0"
   ```

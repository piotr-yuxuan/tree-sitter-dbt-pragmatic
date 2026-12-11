# Release

The version is `metadata.version` in `tree-sitter.json`, and each folder's
`tree-sitter.json` repeats it. A release is a plan that bumps it in the
five files; its tag is the version, without `v`, as `0.1.0` is.

1. Before the merge, in `nix develop`: `make check`, then `make bench`
   with `DBT_PRAGMATIC_FIRST_LISTS` set; without the first lists, `make
   bench-public` runs the rest.
2. Once the merge is on GitHub's `main` and CI has passed on it, CD,
   `.github/workflows/cd.yml`, releases it. `ci/release.py` prints the
   version when every `tree-sitter.json` names the same one, `X.Y.Z`, and
   no tag has it yet; CD then runs `make dist` on Linux and macOS and
   creates the tag and a GitHub release, with the parsers' sources and
   each platform's libraries, packed as
   `tree-sitter-dbt-pragmatic-VERSION-OS-ARCH.tar.gz`, `OS-ARCH` as
   `uname` names them: `linux-x86_64`, `darwin-arm64`. A version already
   tagged releases nothing; versions that disagree fail the run. A failed
   upload normally leaves no tag and no release, and a manual run of CD
   from `main` retries it; a tag left without a release is deleted by
   hand first.
3. Locally, `make dist` writes the same files into `dist/VERSION/`: per
   parser, its library and its sources' tarball, `src/` at its root and no
   symbolic link.

The first release, `0.1.0`, was tagged by hand, before CD:

```bash
git tag -a 0.1.0 -m "tree-sitter-dbt-pragmatic 0.1.0"
```

A tag pushed by hand stops CD from releasing its version.

# Reproduce the support figures

The README's support figures are, per family and per set of public dbt
projects pinned at their commits, the share of `.sql` files that parse
clean: a file is clean when its tree holds no ERROR or MISSING node. The
share is the clean files over all the files, rounded to one decimal.
Macros, the files under a `macros/` folder, are counted apart from the
other files: models, tests, analyses and snapshots alike.

The figures are those of the grammar of plan 020's merge; a later change
of the grammar changes them, and then the README.

## Fetch, generate, count

In `nix develop`, from the repository's root. In a checkout whose path
holds a space, run `export NIX_LDFLAGS="${NIX_LDFLAGS#-rpath $out/lib }"`
first: the shell's `-rpath` of its own output folder splits at the space.

1. Fetch each set's projects at their commits. `bench/fetch` shallow-clones
   each project into `DIR/OWNER__REPO` and checks out its commit; a project
   already at its commit is left as it is:

   ```bash
   bench/fetch ~/.cache/tree-sitter-dbt-pragmatic/corpus bench/corpus.tsv
   ```

   ```bash
   bench/fetch ~/.cache/tree-sitter-dbt-pragmatic/heldout bench/heldout.tsv
   ```

2. Generate the parsers:

   ```bash
   make generate
   ```

3. Count, for a family and a set. `bench/run` prints a row per file on
   standard output and the totals on standard error:

   ```bash
   bench/run standard bench/corpus.tsv ~/.cache/tree-sitter-dbt-pragmatic/corpus > /dev/null
   ```

   With the grammar of plan 020's merge, it prints, for each kind, the
   clean files, all the files, and the share:

   ```text
   other files: 1821 of 1829 clean, 99.6%
   macros: 781 of 787 clean, 99.2%
   ```

   Run it with `snowflake` for the other family, and with
   `bench/heldout.tsv` and its folder for the other set.

## The sets

*Tuned*: the 15 projects that the grammar was developed on, listed with
their commits in `bench/corpus.tsv`.

*Held out*: the most-starred GitHub repositories of dbt Hub packages not in
the tuned set, not BigQuery-only, with at least 20 `.sql` files, as ranked
when chosen, each at its default branch's tip at the time. They have
since guided the grammar's fixes, so they are no longer unseen.

| Project | Commit |
|---|---|
| dbt-labs/dbt-utils | `769ef613b087cd1fa50c0039ca56b1fdabc68cfe` |
| Datavault-UK/automate-dv | `463b2f5eac88c47eb9b9c1682c748103b4d90e11` |
| EqualExperts/dbt-unit-testing | `fbfd8967ddd9b6c919e2ba487e9f37f75950c4e0` |
| dbt-labs/dbt-audit-helper | `71817f0a7fa3df9f63adb90db0cf28f7423f720b` |
| dbt-labs/dbt-external-tables | `e9be0139e9c2c10e3f8226e879dd54792716cf85` |
| calogica/dbt-date | `b79aaaea0420453b8a298520027c10ca5a3c5466` |
| ScalefreeCOM/datavault4dbt | `ce24288ad22c4289f1dbcfe3014cd36605827e68` |
| fivetran/dbt_ad_reporting | `7da04ec4caeb36e086194aa86a9c00c64a2a9d85` |

Left out by the rule: Velir/dbt-ga4 (BigQuery-only), tuva-health/tuva-core
(the tuned set's tuva, renamed) and metaplane/dbt-expectations (a fork of
the tuned set's calogica/dbt-expectations).

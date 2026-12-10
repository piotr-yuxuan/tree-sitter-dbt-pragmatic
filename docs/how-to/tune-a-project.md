# Tune a project for the grammar

Make the grammar parse as many of a dbt project's `.sql` files as it
honestly can: measure, sort each failing file into a class, rewrite only
where the compiled SQL stays the same, and leave the rest. A person
follows the sections in order; a coding agent follows
[For agents](#for-agents), which points to them.

## Measure a project

In `nix develop`, from the grammar's checkout. In a checkout whose path
holds a space, run `export NIX_LDFLAGS="${NIX_LDFLAGS#-rpath $out/lib }"`
first.

```bash
make generate
mkdir -p build/lib
export TREE_SITTER_LIBDIR="$PWD/build/lib"
find /path/to/project -name '*.sql' -not -path '*/target/*' \
  -not -path '*/dbt_packages/*' -not -path '*/logs/*' -not -path '*/.git/*' \
  > build/project.txt
cd standard
tree-sitter parse --quiet --stat --paths ../build/project.txt
```

`target/` holds compiled SQL, for the plain parsers; `dbt_packages/`,
other people's code. On fivetran/dbt_stripe at its pinned commit, the
project's folder written `PROJECT` and the padding trimmed:

```text
PROJECT/models/staging/stg_stripe__invoice.sql            Parse:  0.44 ms  5068 bytes/ms  (ERROR [66, 4] - [66, 20])
PROJECT/models/staging/stg_stripe__invoice_line_item.sql  Parse:  0.24 ms  6772 bytes/ms  (ERROR [50, 9] - [54, 19])
PROJECT/models/staging/stg_stripe__subscription.sql       Parse:  0.20 ms  9761 bytes/ms  (ERROR [56, 8] - [56, 20])

Total parses: 120; successful parses: 117; failed parses: 3; success percentage: 97.50%; average speed: 12293 bytes/ms
```

A line per failing file names its first error, `ERROR` or `MISSING "x"`,
and its range as `[ROW, COLUMN]` counted from zero: `[66, 4]` is line 67,
column 5. The last line gives the clean files and their share. The
command exits 1 when a file fails, and warns on standard error that no
parser directories are configured, which does not matter here.

A range from the file's start to far below means one ERROR holds much of
the file. The inner errors and the missing tokens tell the cause, the
first of them first:

```bash
tree-sitter parse --cst /path/to/file.sql | grep -E 'ERROR|MISSING'
```

**Choose the family.** Run the same command from `snowflake/`. Keep the
family of the project's warehouse: `snowflake` for Snowflake, `standard`
for PostgreSQL, Trino, DuckDB, SQL Server and Oracle. No family matches
BigQuery, Databricks or MySQL yet, and Redshift's escapes are not
documented: keep the one that fails fewer files. A package for several
adapters takes `standard`.

## Triage

For each failing file, find the first error, then the first row that
matches it:

| The first error | Class | Do |
|---|---|---|
| is in a file no dbt project reads: a set-up script, a file outside `dbt_project.yml`'s paths | not to rewrite | leave it out of the measure |
| comes with one family only, at a `\` in a string | not benign | measure it with the other family, or accept it |
| comes with Snowflake only, at `//` inside `{{ }}` or a tag | not to rewrite: grammar gap | report it |
| is inside `copy`, `grant`, `merge`, `create`, `alter` or a T-SQL script | not to rewrite: statement | accept it |
| is at valid SQL of the dialect: `top (n)`, `fetch first`, `connect by`, `interval <expression> hour`, BigQuery ML's ``model `x` `` | not to rewrite: grammar gap | report it |
| is in a test's expected output, invalid on purpose | not to rewrite: fixture | accept it |
| is at `}` or `%}` after a tag outside any macro, or starts at the first macro and ends there | benign | a stray closer |
| is at `and` or `or` after a `{{ macro() }}` | benign | a clause in a macro |
| is a stray or MISSING `)`, near a `{{ '… (' if … }}` or an `{% else %}` | benign or bug | render each branch; a bracket in a string, a bracket in an `else` |
| is at a stray alias, comma or clause between two `if` blocks | benign or bug | render each branch; two `if` blocks read together, the bugs |
| is in prose, a message or YAML in a set block | benign | data in a set block, if you accept a workaround |

Wherever Jinja carries SQL's structure, render every combination of the
branches first: one that renders invalid SQL is a bug, not a rewrite.

## With the tool

`conform/conform.py` does this triage, and the rewrites that are
mechanical. It needs the libraries, `make dist` in `nix develop`, and
Python with py-tree-sitter and Jinja2:

```bash
conform/conform.py check path/to/project
```

`check` prints a line per file that the grammar cannot read, at its first
error, as compilers do and editors read them:

```text
macros/utils/table_operations/get_row_count.sql:11:15: warning: benign: a stray closer outside any macro; see "A stray closer" in docs/how-to/tune-a-project.md [stray-closer]
```

A note is a file to leave or to report: a statement, a gap of the grammar,
a fixture, another dialect's escape, data in a set block. A warning is a
file to rewrite, or to look at: `unknown` says that no rule matched, and
sends you back to the table above. Notes leave the exit status at 0; a
warning makes it 1. Add `--family snowflake` for a Snowflake project.

`fix` makes the rewrites of a stray closer, and of a bracket in a string or
in an `else` whose two sides render under the same condition; it prints a
note per edit, then what `check` prints. `--diff` shows the edits without
writing them, and `--set-blocks` also wraps a set block of text in
`{% raw %}`. A bracket whose two sides render under different conditions is
never fixed: render each branch first. Verify the edits as the next section
says.

As a pre-commit hook, in the project's `.pre-commit-config.yaml`, with the
path of your checkout of this repository:

```yaml
repos:
  - repo: local
    hooks:
      - id: conform
        name: conform
        entry: /path/to/tree-sitter-dbt-pragmatic/conform/conform.py check
        language: python
        additional_dependencies: [tree-sitter==0.25.2, jinja2==3.1.6]
        types: [sql]
```

On the 23 pinned projects, `fix` takes the clean files from 3,506 to
3,511, and `fix --set-blocks` to 3,513, with the standard family; from
3,490 to 3,495, then 3,497, with Snowflake's. Those projects are the rules'
training set: the rules were written from their failing files, and how
precise they are beyond them is not known. [The reference](../reference/conform.md)
lists the rules and the options.

## Verify a rewrite

A rewrite is benign when dbt compiles the same SQL before and after, for
every target the project uses and every value of the vars and flags that
the touched branches test. `dbt compile` connects to the target and runs
what models and macros query at compile time: use a development target.
From the dbt project, per target, here `dev`:

```bash
dbt compile --target dev --target-path target/before-dev
# rewrite
dbt compile --target dev --target-path target/after-dev
cd target/before-dev/compiled
find . -name '*.sql' | while IFS= read -r f; do
  cmp -s <(sed 's/--.*//' "$f" | tr -s '[:space:]' '\n' | grep .) \
         <(sed 's/--.*//' "../../after-dev/compiled/$f" | tr -s '[:space:]' '\n' | grep .) ||
    echo "differs: $f"
done
```

The comparison is word by word, with `--` comments and blank lines
dropped, so that code moved into a comment shows and white space does
not. Its blind spot: a `--` inside a string literal drops the rest of the
line from both sides; read the diff of a rewrite that touches one. The
output stays under `target/`, which the measure leaves out.

Add `--vars` for a var's values, and compile with and without
`--full-refresh`, on a target where the models exist, for
`is_incremental()`. `dbt compile` renders what the models call, for the
target's adapter only: a macro of another adapter is checked only by a
target of that adapter. A macro that only logs or raises shows its
message by `dbt run-operation MACRO --args '…'` before and after.

## Benign patterns

Each pattern gives its shape, a small example, why the grammar fails,
why the rewrite is benign, and files of the pinned projects that show it.
Keep white space between a tag and the SQL next to it: after
`from {{ ref('e') }}` and a new line, `{% if c %}where` joins `where` to
the table's name, and `{% if c %} where` does not.

### A clause in a macro

```sql
{% macro live_only() %}where is_live{% endmacro %}
```

```sql
select * from payments
{{ live_only() }}
and not is_deleted
```

The parser reads `{{ live_only() }}` as a value, not as a `where`, so the
`and` continues nothing. Write the keyword where the clause is, and let a
macro give the condition; the old macro, defined by the new one, keeps
its other callers as they were:

```sql
{% macro live_condition() %}is_live{% endmacro %}
{% macro live_only() %}where {{ live_condition() }}{% endmacro %}
```

```sql
select * from payments
where {{ live_condition() }}
and not is_deleted
```

Benign: `where {{ live_condition() }}` renders what `{{ live_only() }}`
rendered. Verify every model that calls either macro. In
fivetran/dbt_stripe, `models/staging/stg_stripe__invoice.sql:66`,
`stg_stripe__invoice_line_item.sql:52` and `stg_stripe__subscription.sql:55`,
the macro in `macros/staging/livemode_predicate.sql:3`.

### A bracket in a string

```sql
{{ 'with unioned as (' if sources | length > 1 }}
select id from a
{% if sources | length > 1 %}) select * from unioned{% endif %}
```

A string in `{{ }}` is a value: the parser sees the `)` without its `(`,
or the `(` without its `)`. Write the SQL in an `if` block, the bracket in
its first branch, the one the parser reads:

```sql
{% if sources | length > 1 %}with unioned as ({% endif %}
```

Likewise `{{ 'union all' if not loop.last else ')' }}` becomes
`{% if loop.last %}){% else %}union all{% endif %}`. Benign: `{{ 'a' if c }}`
renders `a` or nothing, as `{% if c %}a{% endif %}` does, and
`{{ a if c else b }}` as `{% if c %}a{% else %}b{% endif %}`. Keep the
`-` of any white space control. In ScalefreeCOM/datavault4dbt,
`macros/tables/redshift/link.sql:40` with its `)` at `:103`, and
`nh_link.sql:52` with `:118`; in dbt-labs/dbt-external-tables,
`macros/plugins/redshift/refresh_external_table.sql:32`.

### A bracket in an `else`

```sql
{% for c in columns %}
  {% if loop.first %}with checks as ({% endif %}
  select '{{ c }}' as column_name
  {% if not loop.last %}union all{% else %}) select * from checks{% endif %}
{% endfor %}
```

The parser reads the first branch of each `if` and skips the `else`, so it
never sees the `)`. Negate the condition and swap the branches:

```sql
  {% if loop.last %}) select * from checks{% else %}union all{% endif %}
```

Benign: `if not c`, A, else B is `if c`, B, else A. The else view reads
the `union all`. In dbt-labs/dbt-audit-helper,
`macros/compare_all_columns.sql:53`, its `(` at `:45`.

### Two `if` blocks read together

```sql
select * from {{ ref('events') }}
{% if is_incremental() %}
where loaded_at > (select max(loaded_at) from {{ this }})
{% endif %}
{% if not is_incremental() %} e {% endif %}
qualify row_number() over (partition by id order by loaded_at) = 1
```

The parser reads the first branch of both: an alias after a `where`. Move
the alias's block next to its table:

```sql
select * from {{ ref('events') }}
{% if not is_incremental() %} e {% endif %}
{% if is_incremental() %}
where loaded_at > (select max(loaded_at) from {{ this }})
{% endif %}
qualify row_number() over (partition by id order by loaded_at) = 1
```

Benign: one block renders when the other does not, so no rendered token
moves. Verify with both values of the condition, and keep the moved block
off a line that ends in a `--` comment. In ScalefreeCOM/datavault4dbt,
`macros/tables/redshift/nh_sat.sql:35`.

Two complementary blocks, `{% if c %}a{% endif %} {% if not c %}b{% endif %}`,
become `{% if c %}a{% else %}b{% endif %}`. Where they hold no error,
`macros/tables/postgres/nh_sat.sql:67`, the parser then stops reading `b`
as `a`'s alias. Render both values first: at `:70-71` of the same file,
the two blocks disagree, and that is a bug.

### Data in a set block

```sql
{% set message %}
Model '{{ model.name }}' isn't incremental.
{% endset %}
{% do exceptions.raise_compiler_error(message) %}
```

A set block's body, right after its tag, is read as SQL, a select list
(`docs/reference/limitations.md`, Fragments): prose is no list, and an
apostrophe opens a string that may run to the end of the file. Make the
message a string, or, when it holds no Jinja, wrap it in `{% raw %}`:

```sql
{% set message = "Model '" ~ model.name ~ "' isn't incremental." %}
{% set note %}{% raw %}This text holds no Jinja, and isn't SQL.{% endraw %}{% endset %}
```

Benign for a message: the words are the same, and only the new lines
around them, which the block kept, are gone; where white space matters,
keep it in the string. It is a workaround, not an improvement: skip it to
keep the block. `dbt compile` does not show a message; `dbt run-operation`
does. A Jinja comment after the set tag does not help. Never wrap SQL in
`{% raw %}`: it would hide the SQL from the parser and from every rule.
In dbt-labs/dbt-utils, `macros/jinja_helpers/_is_ephemeral.sql:9`; in
Datavault-UK/automate-dv,
`macros/internal/helpers/logging/error_messages.sql:60` and `:101`,
`macros/materialisations/shared_helpers.sql:9` and
`macros/supporting/ghost_records/create_ghost_record.sql:54`; in
dbt-labs/dbt-codegen,
`integration_tests/tests/test_generate_model_yaml_upstream_descriptions.sql:8`.

### A stray closer

```sql
{% macro row_count(relation) %}select count(*) from {{ relation }}{% endmacro %}}
```

Delete the `}`. A stray `%}` after a comment between macros is worse: one
ERROR starts at the file's first macro and ends at the stray `%}`, and the
macros inside it lose their structure. Benign: dbt reads a macro file for
its macros, and never renders the text between them. In
elementary-data/dbt-data-reliability,
`macros/utils/table_operations/get_row_count.sql:11`; in
brooklyn-data/dbt_artifacts,
`macros/database_specific_helpers/type_helpers.sql:51`, whose ERROR runs
from line 3.

## Bugs

The grammar's error is often the first sign of SQL that one combination
of target, vars or flags renders wrong. A fix changes the compiled SQL,
by design: it is not a rewrite, and it goes to the code's owner.

```sql
select
  s.*,
  {% if target.type == 'databricks' %}, date(started_at) as started_on{% endif %}
  c.converted
from s join c using (id)
```

On Databricks this renders `s.*, , date(started_at) as started_on
c.converted`; the fix puts the comma after the item, inside the `if`. In
snowplow/dbt-snowplow-web,
`custom_example/models/snowplow_web_custom_modules/sessions/snowplow_web_sessions_custom.sql:27-31`.

In ScalefreeCOM/datavault4dbt, `macros/tables/postgres/nh_sat.sql:70-71`,
two complementary `if` blocks hold a `)` in one only: an incremental run
of a single-batch source leaves a `(` open. The fix is one `if` and an
`else`, the `)` after the `endif`.

## What to leave

- **Statements other than a query**: `copy`, `grant`, `merge`, `create
  external table`, `alter`, a T-SQL script. The grammar reads queries;
  a statement is its keyword and loose text, in which a clause word still
  opens a clause. Among them tuva-health/tuva's
  `macros/cross_database_utils/load_seed.sql:105`, dbt-external-tables'
  DDL and `copy` macros, datavault4dbt's Exasol `merge`, and
  brooklyn-data/dbt_artifacts' `init-scripts/sqlserver/init.sql`, which
  no dbt project reads: leave such a file out of the measure.
- **Grammar gaps**: valid SQL or Jinja that the grammar lacks. T-SQL's
  `select top (expression)` (datavault4dbt's
  `macros/tables/sqlserver/control_snap_v0.sql:30`), Oracle's `fetch first
  row only`, Exasol's `connect by`, BigQuery's `interval <expression>
  hour`, BigQuery ML's ``model `x` ``, and, with Snowflake, Jinja's floor
  division `//` (automate-dv's
  `macros/internal/helpers/logging/logging_helpers.sql:18`).
- **Fixtures**: a test's expected output, invalid on purpose (dbt-codegen's
  `integration_tests/tests/test_generate_model_import_ctes.sql:43`).
- **Another dialect's escapes**: `escape '\'` in Oracle, Exasol and Trino
  macros under the Snowflake family, where a backslash escapes the quote.
  Any rewrite changes what that dialect reads.

Each of them would parse once hidden in a Jinja string,
`{{ "fetch first row only" }}`, or wrapped in `{% raw %}`, and render the
same. Do neither: the file would parse, but its SQL would be gone from
the tree.

**To exclude a file**, leave it out of the measure (`grep -v` on the
paths file), give an ast-grep rule `ignores`, or accept it and say why:

```yaml
id: refs
language: dbtpragmatic
rule:
  kind: dbt_ref
ignores:
  - macros/plugins/snowflake/**
```

## What to report

To the grammar: a grammar gap, with the family, the commit, the smallest
file that fails, `tree-sitter parse`'s output for it, and the dialect's
documentation of the construct. Statements are by design, and prose in a
set block is a known limitation (`docs/reference/limitations.md`): report
them only with a use for their structure.

To a package's maintainers: a bug found in its code, with the target and
the rendered SQL. Never edit a package under `dbt_packages/`: dbt
replaces it on the next `dbt deps`.

## For agents

Do only this, in this order, and change nothing else.

1. **Ask** the user which targets to compile against, a development one
   by preference. Never use a production target without the user's word,
   and take target names from the user or `dbt debug`, never by reading
   the credentials of `profiles.yml`. Run only `dbt deps` and
   `dbt compile`, and `dbt run-operation` for a macro that only logs or
   raises.
2. **Measure** with both families, as [Measure a project](#measure-a-project)
   says, and record each failing file and the summary line.
3. **Classify** each failing file by [Triage](#triage), from its first
   inner error, and record the file, the error, the class and the
   pattern. A file under `dbt_packages/` is reported, never rewritten.
4. **Rewrite** only the class benign, by one of the
   [benign patterns](#benign-patterns), changing only the lines it names;
   data in a set block only when the user asks for it.
5. **Prove** each rewrite with the commands of
   [Verify a rewrite](#verify-a-rewrite), on each agreed target and each
   value of the vars and flags that the touched branches test. On any
   difference, revert, and classify the file again. A rewrite that no
   agreed target compiles is not made: list it as unverified.
6. **Do not fix bugs**: report each with the combination and the SQL it
   renders, and fix it only when the user asks.
7. **Never** hide SQL in a Jinja string or `{% raw %}`, edit
   `dbt_packages/`, or rewrite a statement, a fixture, another dialect's
   escape or a grammar gap.
8. **Measure again**, and stop when the count of failing files no longer
   moves, or when only classes other than benign remain. Report the files
   and their classes, the counts before and after, the rewrites left
   unverified, the bugs, and what to report to the grammar and to
   packages.

## What you can expect

On the 23 pinned projects of `bench/corpus.tsv` and `bench/heldout.tsv`,
with the grammar of plan 020's merge, 36 files fail with the standard
family. Fewer than half are edge cases with a rewrite that compiles the
same:

- 15 are benign: 8 write SQL as SQL where Jinja carried its structure,
  which reads better anyway; 5 turn prose in a set block into a string or
  a `{% raw %}` block, a workaround; 2 delete a stray `}` or `%}`.
- 2 are bugs: some combination of target, vars or flags renders wrong
  SQL, and the fix changes it.
- 19 are not to rewrite: statements such as `copy`, `grant` and `merge`,
  dialect syntax that the grammar lacks, and test fixtures.

The Snowflake family fails 16 more: 14 at another dialect's escapes, in
macros written for Oracle, Exasol and Trino, and 2 at Jinja's `//`, a
grammar gap. The standard family fails none that Snowflake parses.

With the standard family, 12 of the 23 projects parse every file as they
are. Tuning removes the benign failures only, so a project reaches 99.5%
when at most one file in 200 is a statement, a grammar gap or a fixture.
A project of models and portable macros can reach 100%; one that ships
DDL, `copy`, `grant` or dialect-specific macros stays below, and that is
the honest ceiling: what is left there is not to rewrite.

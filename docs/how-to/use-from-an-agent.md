# Use the grammar from an agent

How an agent, or a person, queries and rewrites a dbt project with
ast-grep and this grammar. The parsers give ast-grep a tree of a
project's SQL and Jinja, so that a rule finds dbt's calls, CTEs, clauses
and expressions by what they are rather than by their text, and rewrites
them in place. The claims below were observed with ast-grep 0.51.3 and
tree-sitter 0.27.1. Every rule block on this page is run by
`tests/ast-grep/run` on `tests/ast-grep/recipes/`, with the matches that
`tests/ast-grep/recipes.tsv` expects.

## Checklist

1. Read the tree of a real file before writing a rule (The loop).
2. Match dbt's calls and the clauses by `kind`; keep patterns for SQL's
   shapes, with a `context` and a `selector`.
3. Give `inside` and `has` a `stopBy: end`, unless the parent or a child
   is meant.
4. Prove a rule on a line it must match and on one it must not.
5. Before answering "none", "all" or "every place", run the blind
   spots' recipes on the same files, and compare with a grep.

## What it answers, and what it does not

It answers where things are in the text: every `ref`, `source`,
`config`, `var`, `env_var`, `this`, `is_incremental()` and macro call;
each CTE by name; the clauses, `select` to `limit`, with their joins;
SQL's expressions, from a column to a window function. It reads a file
alone, without dbt, a profile or a warehouse.

It does not answer what dbt computes. Lineage across files and
packages, a model's columns and their types, the SQL that dbt runs and
the YAML files are not in the tree. For what depends on what, dbt's
manifest is the authority: `dbt parse`, then `target/manifest.json`, or
`dbt ls --select +model`. For the SQL that runs, use a plain parser on
`target/compiled/`. The grammar reads the first branch of each `if` and
some tags whole (Pitfalls); the README's figures give how much of a
project it reads.

## Set up

`make dist`, in `nix develop`, writes one library per parser into
`dist/VERSION/` ([Install the parsers](install.md)):

| Parser | Library | `languageSymbol` | Reads |
|---|---|---|---|
| standard | `libtree-sitter-dbt-pragmatic.so` | `tree_sitter_dbt_pragmatic` | a project's files, standard family |
| Snowflake | `libtree-sitter-dbt-pragmatic-snowflake.so` | `tree_sitter_dbt_pragmatic_snowflake` | a project's files, Snowflake family |
| plain | `libtree-sitter-dbt-pragmatic-plain.so` | `tree_sitter_dbt_pragmatic_plain` | compiled SQL, standard family |
| Snowflake plain | `libtree-sitter-dbt-pragmatic-snowflake-plain.so` | `tree_sitter_dbt_pragmatic_snowflake_plain` | compiled SQL, Snowflake family |

ast-grep takes a parser as a custom language in `sgconfig.yml`. Its name
is a file type, which must be letters and digits: `dbt_pragmatic` makes
ast-grep fail with "file pattern must compile". The metavariable's `$`
starts a parameter in SQL, so `expandoChar` replaces it with `µ`, a
letter in both SQL's and Jinja's identifiers:

```yaml
customLanguages:
  dbtpragmatic:
    libraryPath: /path/to/dist/0.1.0/libtree-sitter-dbt-pragmatic.so
    extensions: [sql]
    languageSymbol: tree_sitter_dbt_pragmatic
    expandoChar: µ
```

One configuration reads `.sql` with one parser: for a Snowflake project,
name the Snowflake library and symbol; for compiled SQL, write a second
configuration and pass it with `-c`. The rules on this page name the
language `dbtpragmatic`; put in the name of yours.

ast-grep 0.51 loads a custom language only with `--custom-languages
allow`. A pattern, a rule file, or a rule given inline:

```bash
ast-grep run --custom-languages allow -c sgconfig.yml --lang dbtpragmatic -p '{{ source($S, $T) }}' models/
ast-grep scan --custom-languages allow -c sgconfig.yml --rule rule.yml --json=stream models/
ast-grep scan --custom-languages allow -c sgconfig.yml --inline-rules "$(cat rule.yml)" models/
```

Quote a pattern in single quotes, or the shell expands `$S`.
`--json=stream` prints a JSON object per match, one per line: `ruleId`,
`file`, `text`, `range.start.line` and `range.start.column`, both
counted from 0, and `replacement` when the rule has a `fix`; `-U`
applies the fixes. ast-grep reads the files whose extension the
configuration names, and skips hidden files and what `.gitignore`
ignores, often `target/` and `dbt_packages/`: `--no-ignore vcs` reads
those.

## The loop

1. **Read the tree.** For a file:

   ```bash
   tree-sitter parse --lib-path dist/0.1.0/libtree-sitter-dbt-pragmatic.so --lang-name dbt_pragmatic models/orders.sql
   ```

   Without tree-sitter's command, `--debug-query=ast` prints a
   snippet's tree, and prints it even when it then rejects a pattern of
   several nodes:

   ```bash
   ast-grep run --custom-languages allow -c sgconfig.yml --lang dbtpragmatic --debug-query=ast -p 'select coalesce(a, 0) from {{ ref("x") }}' .
   ```

   Write that snippet with names, not metavariables: `--debug-query`
   shows a pattern before `expandoChar` turns `$A` into `µA`, so a
   metavariable shows as a `parameter` or a `jinja_rest`, though it
   matches as a name.
2. **Write the rule.** A `kind` and relational rules (`inside`, `has`,
   `follows`, `precedes`) for dbt's nodes and for clauses; a pattern
   for an expression, with a `context` and a `selector`. Node kinds
   lists the kinds and their fields.
3. **Prove it.** Run it on a file that holds the construct and on one
   that holds a near miss; read both results.
4. **Count.** Compare the number of matches with a grep. Where grep
   finds more, look at what it found: a comment, which the rule
   rightly skips; a branch that the parser does not read; a tag that it
   reads whole. Where the rule finds more, the grep was too narrow.
5. **Look at the blind spots** before reporting "none": the files that
   do not parse cleanly, the skipped branches and the unread tags of the
   same files (Recipes, Blind spots).

Rules combine through `--json=stream`. For CTEs that no query uses, take
the names that `cte-names` finds and remove, file by file, those that
`table-names` finds. A CTE that only Jinja names, as a macro that
unions CTEs by a list of names, then shows as unused: grep each name
before reporting it.

## Node kinds

The kinds that rules use most; each parser's `src/node-types.json`, in
its source tarball, lists all of them.

| Kind | What | Fields |
|---|---|---|
| `dbt_ref` | `ref(...)`, also `pkg.ref(...)` and `builtins.ref(...)` | `object`, the qualifier |
| `dbt_source` | `source(...)` | `object` |
| `dbt_config` | `config(...)` | |
| `dbt_var`, `dbt_env_var` | `var(...)`, `env_var(...)` | |
| `dbt_this`, `dbt_is_incremental` | `this`, `is_incremental()` | |
| `macro_call` | any other call inside Jinja | `function` |
| `jinja_keyword_argument` | `name=value` in a call | `name`, `value` |
| `jinja_string` | a string in Jinja, its quotes included | |
| `jinja_expression` | `{{ ... }}` | |
| `templated_comment` | a SQL comment that holds `{{ }}`, as `-- depends_on:` | |
| `jinja_set_tag`, `jinja_if_tag`, `jinja_for_tag`, `jinja_do_tag` | a tag whose head is read | |
| `jinja_tag` | a tag read whole | |
| `jinja_block_tag` | `{% macro %}`, `{% endmacro %}` and other block tags | |
| `skipped_branch` | an `elif` or `else` branch, unparsed | |
| `cte` | a CTE | `name`, `columns` |
| `with_clause`, `select_clause`, `from_clause`, `join_clause`, `where_clause`, `group_by_clause`, `having_clause`, `qualify_clause`, `order_by_clause`, `limit_clause` | the clauses, siblings in their query | |
| `select_item` | an item of a select list | `value`, `alias` |
| `relation` | a table in a `from` or a `join` | `table`, `alias` |
| `table_reference` | a table's name, or the `{{ ref(...) }}` in its place | |
| `join_condition` | `on ...` or `using (...)` | |
| `set_operation` | `union`, `union all` and the others, alone | |
| `subquery` | `(select ...)` | |
| `function_call` | `f(...)` | `function`, `arguments`, `window` |
| `cast_expression` | `cast(x as t)` and `x::t` | `value`, `type` |
| `column_reference` | a column, `t.c`, or a function's name | |
| `binary_expression` | `a = b`, `a and b` and the others | `left`, `operator`, `right` |
| `select_fragment`, `cte_fragment` | a macro's body read as a select list or as CTEs | |
| `loose` | text read without structure | |
| `ERROR` | text the parser could not read | |

## Pitfalls

### An expression alone matches only loose text

A pattern of an expression finds a macro body or two and misses every
`select`. Alone, `coalesce($A, 0)` has no clause to stand in, so it
parses as loose text, and it matches only text that the parser read as
loose too, token for token: a macro's body, say, where the argument is
a column and not a `{{ }}`. Partial results that look complete, and no
error.

```yaml
id: wrong-bare-expression
# Wrong: matches loose text only, never a select list.
language: dbtpragmatic
rule:
  pattern: coalesce($A, 0)
```

Give the pattern a context and select the node:

```yaml
id: expression-in-context
language: dbtpragmatic
rule:
  pattern:
    context: select coalesce($A, 0)
    selector: function_call
```

### A pattern of several clauses is an error

Clauses are flat, with no statement node: `select * from {{ ref($M) }}`
is two nodes, and ast-grep stops with "Multiple AST nodes are detected"
(`docs/reference/limitations.md`, Statements). Match one clause, and its
neighbours with `follows`, `precedes`, `inside` or `has`: the recipe
`select-star-from-a-model` is that pattern as a rule.

### `inside` and `has` look one level away

`inside` checks the parent only, `has` the children only, and `follows`
and `precedes` the adjacent sibling only. A `ref` in a `from` clause
sits in a `jinja_expression`, in a `table_reference`, in a `relation`,
so this
matches nothing:

```yaml
id: wrong-direct-parent
# Wrong: matches nothing; the parent of a dbt_ref is a jinja_expression.
language: dbtpragmatic
rule:
  kind: dbt_ref
  inside:
    kind: from_clause
```

`stopBy: end` searches every ancestor, descendant or sibling: the recipe
`joined-models`.

### Patterns match names by their text

A pattern's keywords match in any case, but its names, strings and
numbers match by their text: `coalesce($A, 0)` misses `COALESCE(x, 0)`,
and `'stg_orders'` misses `"stg_orders"`. Match the name with a `regex`
instead, and mind that a `regex` searches the node's text: anchor it
with `^` and `$`, and give it `(?i)` to ignore case.

```yaml
id: any-case
language: dbtpragmatic
rule:
  kind: function_call
  has:
    field: function
    regex: ^(?i)coalesce$
```

### Blocks are siblings, not parents

The body of `{% if %}`, `{% for %}` or `{% macro %}` is not inside its
tag: tags and clauses stand side by side, and an `if` tag inside a
`where` clause sits in its expression. So "inside an `is_incremental()`
block" or "inside the macro `x`" cannot be written with `inside`. Match
the tag itself, as `incremental-filters` does, or a clause that
`follows` it with `stopBy: end`, and check the lines by hand. A macro's
body is read as a list of select items or of CTEs where it is one, a
`select_fragment` or a `cte_fragment`, and as loose text otherwise
(`docs/reference/limitations.md`, Fragments).

### Only the first branch is read

The parser reads the first branch of each `if`; a `skipped_branch` holds
every `elif` and `else` branch, unparsed, so nothing in them is in the
tree:

```yaml
id: wrong-first-branch
# Wrong: matches nothing; these refs stand in an elif and an else branch.
language: dbtpragmatic
rule:
  kind: dbt_ref
  has:
    kind: jinja_string
    regex: ^'(ci|dev)_orders'$
    stopBy: end
```

The recipe `skipped-branches` finds them. For an `else` branch, the else
view ([The else view](../else-view.md)), a script of this repository,
blanks every byte but the `else` branches' and keeps lines and columns,
so that the same rule runs on its output; `GRAMMAR` is this repository's
path:

```bash
find models -name '*.sql' | while read -r f; do mkdir -p "view/$(dirname "$f")"; python3 -I "$GRAMMAR/else-view/else_view.py" "$f" --blank > "view/$f"; done
```

The else view shows an `else` branch only where no outer `if` with an
`else` encloses it: one inside the first branch of such an `if` is
blanked with that branch. No pass shows an `elif` branch. To find every
place a name stands, grep it too, and read the branches where grep finds
it and the rule does not.

### Some tags are read whole

A tag whose head the parser does not read is one `jinja_tag`, with
nothing inside: a `set` whose value is a dict, `{% set relations =
{'orders': ref('stg_orders')} %}`, hides its `ref`, as do the head of a
`{% call %}` (its body is read) and a macro's arguments
(`docs/reference/limitations.md`, Tags). The recipe `unread-tags` finds
them; grep inside what it finds.

### `{{ ref($A) }}` is narrower than `kind: dbt_ref`

The pattern matches a `ref` of one argument written directly in `{{ }}`,
and none of `ref('shop', 'm')`, `shop_utils.ref('m')`, or a `ref` passed
to a macro:

```yaml
id: wrong-ref-pattern
# Wrong for every ref: one argument, unqualified, directly in {{ }}.
language: dbtpragmatic
rule:
  pattern: "{{ ref($A) }}"
```

`kind: dbt_ref` matches them all, the qualifier in its field `object`:
the recipe `refs-to-a-model`. And ast-grep matches no comma to nothing,
so `$$$` after a comma needs at least one argument: this matches
`ref('shop', 'm')`, not `ref('m')`.

```yaml
id: ref-with-more-arguments
language: dbtpragmatic
rule:
  pattern: "{{ ref($A, $$$) }}"
```

### A parse error moves structure

In `select order_id, (amount` then `from {{ ref('stg_orders') }}`, the
`(` is never closed: the parser closes it at the end of the file with a
`MISSING` node, so the `from` and its `ref` land in the select list, and
a rule on `from_clause` misses them without a word. ast-grep matches an
`ERROR` (the recipe `parse-errors`) but rejects `kind: MISSING`;
`tree-sitter parse --quiet` prints a line for each file with either, the
first such node at its end, and nothing for a clean file. The matches in
those files deserve a second look:

```bash
find models -name '*.sql' | xargs tree-sitter parse --quiet --lib-path dist/0.1.0/libtree-sitter-dbt-pragmatic.so --lang-name dbt_pragmatic
```

### The wrong family misreads strings and comments

The standard family reads `\'` as the end of a string and `//` as an
operator; the Snowflake family reads `\'` as an escaped quote and `//`
as a comment. With the wrong one, a string or a comment swallows the
code after it. Name the library of the project's family (the README's
"Dialect families"); a burst of parse errors in otherwise ordinary files
hints at the wrong one.

## Recipes

### References

Every reference to a model, whatever its form, in the branches that the
parser reads (Pitfalls, "Only the first branch is read"):

```yaml
id: refs-to-a-model
language: dbtpragmatic
rule:
  kind: dbt_ref
  has:
    kind: jinja_string
    regex: ^['"]stg_orders['"]$
    stopBy: end
```

Rename it, with `-U` to apply the fix. It rewrites the name wherever it
stands as a string argument of a `ref`, a package's name included, and
in single quotes; the model's file and its YAML are yours to rename:

```yaml
id: rename-a-model
language: dbtpragmatic
rule:
  kind: jinja_string
  regex: ^['"]stg_orders['"]$
  inside:
    kind: dbt_ref
    stopBy: end
fix: "'stg_shop_orders'"
```

The models that a query joins, rather than selects from:

```yaml
id: joined-models
language: dbtpragmatic
rule:
  kind: dbt_ref
  inside:
    kind: join_clause
    stopBy: end
```

The tables of one source:

```yaml
id: sources-of-a-system
language: dbtpragmatic
rule:
  pattern: "{{ source('shop', $T) }}"
```

### Configuration

Incremental models whose `config(...)` sets no `unique_key`, which
append rather than merge with most adapters' default strategy, however
the `config(...)` is spread over its lines; a `unique_key` set in
`dbt_project.yml` or in a YAML file is not in the tree:

```yaml
id: incremental-without-unique-key
language: dbtpragmatic
rule:
  kind: dbt_config
  has:
    kind: jinja_keyword_argument
    regex: ^materialized\s*=\s*['"]incremental['"]$
    stopBy: end
  not:
    has:
      kind: jinja_keyword_argument
      regex: ^unique_key\b
      stopBy: end
```

The `{% if is_incremental() %}` tags, where a model filters its new
rows:

```yaml
id: incremental-filters
language: dbtpragmatic
rule:
  kind: jinja_if_tag
  has:
    kind: dbt_is_incremental
```

### Macros

The calls of one package's macros:

```yaml
id: package-macro-calls
language: dbtpragmatic
rule:
  kind: macro_call
  has:
    field: function
    regex: ^dbt_utils\.
```

### Structure

A model's outline, the name of each CTE:

```yaml
id: cte-names
language: dbtpragmatic
rule:
  kind: identifier
  inside:
    kind: cte
    field: name
```

The names that `from` and `join` clauses read, the other half of
finding unused CTEs (The loop); a qualified `ref`'s qualifier,
`shop_utils` in `shop_utils.ref(...)`, is one of them:

```yaml
id: table-names
language: dbtpragmatic
rule:
  kind: identifier
  inside:
    kind: table_reference
    stopBy: end
```

The final `select *` of a file, outside any CTE:

```yaml
id: final-select-star
language: dbtpragmatic
rule:
  kind: select_clause
  regex: ^(?i)select\s+\*$
  inside:
    kind: source_file
```

A `from {{ ref(...) }}` right after a `select *`, a pattern of two
clauses written as one clause and its neighbour:

```yaml
id: select-star-from-a-model
language: dbtpragmatic
rule:
  kind: from_clause
  has:
    kind: dbt_ref
    stopBy: end
  follows:
    kind: select_clause
    regex: ^(?i)select\s+\*$
```

A `union` that removes duplicates, where `union all` may have been
meant; a set operation is its keyword alone:

```yaml
id: union-without-all
language: dbtpragmatic
rule:
  kind: set_operation
  regex: ^(?i)union$
```

A join with no condition that is not a `cross` or a `natural` join:

```yaml
id: join-without-condition
language: dbtpragmatic
rule:
  kind: join_clause
  not:
    any:
      - has:
          kind: join_condition
      - regex: ^(?i)(cross|natural)\s
```

### Expressions

Every use of a column, alone or qualified, in any case:

```yaml
id: column-uses
language: dbtpragmatic
rule:
  kind: column_reference
  regex: ^(?i)(\w+\.)?amount$
```

`expression-in-context` and `any-case`, under Pitfalls, find a
function's calls.

### Blind spots

What the parser could not read:

```yaml
id: parse-errors
language: dbtpragmatic
rule:
  kind: ERROR
```

The `elif` and `else` branches that it skipped:

```yaml
id: skipped-branches
language: dbtpragmatic
rule:
  kind: skipped_branch
```

The tags that it read whole, but closing tags:

```yaml
id: unread-tags
language: dbtpragmatic
rule:
  kind: jinja_tag
  not:
    regex: ^\{%-?\s*end
```

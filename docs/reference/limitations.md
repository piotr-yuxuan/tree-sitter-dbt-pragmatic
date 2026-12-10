# Limitations

What the grammar does not do, and why.

## Statements

Clauses are flat: a file's tree holds `select_clause`, `from_clause`,
`where_clause` and the others side by side, with no node for the statement
they make. So an ast-grep pattern of several clauses, `select * from $T`,
is several nodes, which ast-grep rejects as a pattern; a pattern of one
clause, a `kind` rule with `inside`, or a pattern with a `context` and a
`selector` matches.

A `statement` node, clauses grouped up to a `;` or a Jinja boundary, was
measured on the 15 pinned projects (plan 019, step 5) and not kept, as
decision 19 asks: it cost no file and 61 slots, but two files lost
structure. In a long CTE of `select … union all select …` whose items
hold `{{ }}`, the parser keeps several readings of each item; the extra
level made it drop the clauses' reading for loose text in
tuva's `check_stable_id_hash_contract.sql` and
`check_logical_supported_date_range_macro.sql`.

## Jinja's expressions

Inside `{{ }}`, a tag's head and a comment's `{{ }}`, the grammar reads
dbt's values and Jinja's expressions over them: attributes, calls,
subscripts, lists, dicts, tuples, operators by Jinja's precedence, filters,
tests and `x if c else y`. It is not a grammar of Jinja: its statements
stay tags, read whole, and what the expressions do not cover stays an
opaque `jinja_rest` after the last value read, never an error. Among
what stays a rest: slices, `x[1:]`; `*args` and `**kwargs`; a filter or
test whose argument is not a call's, `x | f y`; the inside of a dict
whose value starts with a `{`. On the 15 pinned projects, rests hold
3,073 bytes, against 123,704 before the expressions were read.

A `ref` or a `source` that a name qualifies, a package's wrapper,
`{{ dbt_unit_testing.ref('m') }}`, or `builtins.ref('m')` and
`builtins.source('s', 't')`, is a `dbt_ref` or a `dbt_source`, as dbt's,
the name in its field `object`. The node starts at that name and its text
holds `NAME.`: where the reference's own word starts is its `ref` or
`source` token, after the `.`. Only a name qualifies, and not one of
dbt's own words: `a.b.ref(…)`, `(x).ref(…)` and `var.ref(…)` stay macro
calls, and `{{ node.ref }}`, with no call, an attribute.

## Tags

A tag is parsed only when the whitelist reads it: `set a[, b] = V`,
`if V`, `for a[, b] in V` and `do V`, V starting with a dbt value and
holding no `{` outside a string, in at most 1,024 bytes. Any other tag,
`{% call %}`, `{% macro %}`'s arguments, a dict as a value, is one opaque
`jinja_tag`.

## Fragments

A macro's or a set block's body, right after its block tag, may be read
as a select list's fragment, `cast(null as text) as a, b`: a
`select_fragment` of `select_item` nodes. Only there: elsewhere loose text
stays loose, since the readings a fragment adds cost files. A body that
starts like a fragment and turns to prose may fail where loose text would
not: automate-dv's `shared_helpers.sql`, of the held-out set, sets an
error message, `Model '{{ model.unique_id }}' does not include …`.

A body there may also be a list of CTEs, as a macro emits for its
caller's `with`: a `cte_fragment` of `cte` nodes, each after any number
of `{{ }}`, `{{ 'WITH ' -}} a as (…)` or `{{ log(…) }} a as (…)`. Each
item holds a CTE, so a body that is a `{{ }}` alone stays that `{{ }}`.

A clause may end after any item of a list, so a block tag may stand
there, and a `with` that a set block interrupts ends at its `{% set %}`.
Its CTEs after `{% endset %}` are a `cte_fragment`: CTEs, but the parser
cannot see that they belong to that `with`.

In a `with` list, a `{{ }}` may stand before a CTE with no comma,
`a as (…), {{ log(…) }} b as (…)`. What stays as it was:

- a set block right after `with` is an ERROR: no block tag may stand
  before the list's first item, so the set tag is read over as any tag,
  and its body as the list;
- a `{{ }}` after a CTE and before its comma, `a as (…) {{ m() }}, b as
  (…)`, ends the list, and the later CTEs are loose text; a set block
  there ends it too, and the later CTEs are a `cte_fragment`.

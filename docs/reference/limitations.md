# Limitations

What the grammar does not do, and why.

## Statements

Clauses are flat: a file's tree holds `select_clause`, `from_clause`,
`where_clause` and the others side by side, with no node for the statement
they make. So an ast-grep pattern of several clauses, `select * from $T`,
is several nodes and matches nothing; a pattern of one clause, a `kind`
rule with `inside`, or a pattern with a `context` and a `selector` does.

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

## Tags

A tag is parsed only when the whitelist reads it: `set a[, b] = V`,
`if V`, `for a[, b] in V` and `do V`, V starting with a dbt value and
holding no `{` outside a string, in at most 1,024 bytes. Any other tag,
`{% call %}`, `{% macro %}`'s arguments, a dict as a value, is one opaque
`jinja_tag`.

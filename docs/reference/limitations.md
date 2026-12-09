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

#!/usr/bin/env -S python3 -I
# SPDX-License-Identifier: EUPL-1.2 OR GPL-3.0-or-later
"""Check that queries/jinja/refs.scm finds every reference of test/fixtures/.

The list below was written by reading the fixtures: each `ref` and `source`,
in a `{{ }}`, a whitelisted head or a comment, as `path:line text`. Exits
non-zero, printing the difference, when a Jinja parser finds another list.
"""

import sys
from pathlib import Path

import tree_sitter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench"))
import trees

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "test" / "fixtures"
EXPECTED = {
    "shop/analyses/order_counts.sql:1 ref('stg_orders')",
    "shop/models/marts/customers.sql:4 ref('orders')",
    "shop/models/marts/customers.sql:5 ref('stg_customers')",
    "shop/models/marts/orders.sql:12 ref('stg_orders')",
    "shop/models/marts/orders.sql:16 ref('stg_customers')",
    "shop/models/staging/stg_customers.sql:5 ref('raw_customers')",
    "shop/models/staging/stg_orders.sql:4 ref('raw_orders')",
    "shop/snapshots/orders_snapshot.sql:3 ref('stg_orders')",
    "shop/tests/assert_positive_amount.sql:1 ref('stg_orders')",
    "sources/models/staging/stg_events.sql:2 ref('stg_customers')",
    "sources/models/staging/stg_events.sql:7 source('tracking', 'events')",
    "sources/models/staging/stg_payments.sql:7 source('stripe', 'payments')",
    "sources/models/staging/stg_payments.sql:9 ref('stg_orders')",
}


def main() -> int:
    """Check each Jinja parser; return the exit status."""
    source = (ROOT / "queries" / "jinja" / "refs.scm").read_text()
    status = 0
    for parser in ("standard", "snowflake"):
        language = trees.language(parser)
        query = tree_sitter.Query(language, source)
        found = set()
        for path in sorted(FIXTURES.rglob("*.sql")):
            text = path.read_bytes()
            tree = tree_sitter.Parser(language).parse(text)
            captures = tree_sitter.QueryCursor(query).captures(tree.root_node)
            name = path.relative_to(FIXTURES).as_posix()
            for nodes in captures.values():
                for node in nodes:
                    found.add(f"{name}:{node.start_point.row + 1} {node.text.decode()}")
        if found != EXPECTED:
            status = 1
            sys.stderr.write(f"{parser}: missing {sorted(EXPECTED - found)}, "
                             f"unexpected {sorted(found - EXPECTED)}\n")
    return status


if __name__ == "__main__":
    sys.exit(main())

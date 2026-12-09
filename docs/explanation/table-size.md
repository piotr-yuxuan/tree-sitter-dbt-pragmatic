# Table size and structured extras

Spike 5 found that parsing the heads of four tags cut the parse actions'
slots, from spike 4's 6,975 to 5,240, while the states grew, and could not
say why. Plan 019 measured it again on the port (step 6): `bench/slot-fall`
builds the standard parser with the three parts of `heads` alone, in pairs
and together, and writes their slots to `bench/slot-fall.tsv`.

The table below is that record, of the grammar at step 6. Step 7 then gave
the scanner the tags and the comments, so these parts no longer exist
apart, and `bench/slot-fall` went with them; a checkout of the commit
"Measure the slot fall, part by part" reproduces the table. At the tip of
plan 019, the standard parser, heads on, has 4,990 states, 1,796 large
states and 7,686 slots: `bench/slots` reads them.

## What falls

| Build                     | Slots | States | Large states |
|---------------------------|------:|-------:|-------------:|
| base, heads off           | 9,423 |  4,228 |        1,399 |
| `comment`                 | 6,770 |  4,352 |        1,471 |
| `tag-sequence`            | 6,770 |  4,352 |        1,459 |
| `heads`                   | 7,158 |  4,611 |        1,598 |
| `comment` + `tag-sequence`| 6,786 |  4,357 |        1,486 |
| all three                 | 7,192 |  4,620 |        1,934 |

The fall is 2,231 slots, base to all. The `comment` change alone, `{{ }}`
read inside a `--` comment, accounts for all of it and more (2,653);
`jinja_tag` as a sequence, `tag-sequence`, does exactly as much. What the
two share is not their tokens but their kind: each makes an extra a rule,
not a token. One structured extra is enough; a second changes nothing.

## Where the entries go

The slots count the entries of `ts_parse_actions`, the action lists that
the states share, which a 16-bit index reaches. A structured extra makes
fewer of them: the distinct lists fall from 3,772 to 2,921, and the lists
kept twice, once reusable and once not, from 827 to 352. But the entries
move rather than vanish:

| Build      | Large states × symbols | Small table | Library |
|------------|-----------------------:|------------:|--------:|
| base       |                526,024 |     129,762 | 2.64 MB |
| `comment`  |                558,980 |     159,863 | 2.69 MB |
| all three  |                763,930 |     190,702 | 2.87 MB |

So structured extras do not make the parser smaller: the per-state tables
grow, and the library with them.

## What it means for structured extras

- They are not a way to shrink the parser. They lower the pressure on the
  one table whose index has a hard limit, the parse actions' 65,535 slots,
  and the budget of plan 019, 32,767, watches that table; the price is
  paid in states and in the library's size.
- The first structured extra takes the whole effect; the heads' four rules
  add states (from 4,352 to 4,620) for the structure they parse.
- A grammar near the slot limit can trade slots for states this way; one
  far from it, as this one is, gains nothing it needs.

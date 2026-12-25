# Folding Order Details SQL projections

The compiler removed two column-renaming SELECTs. SQL shrank from 8,496 to 6,266 ASCII bytes (26.2%). With default Npgsql settings the folded endpoint was faster in 38 of 48 paired rounds. With auto-prepare it won 20 of 48. The prepared results include a 7.1% slowdown for random IDs. Treat these as local observations on PGlite 0.6.3 (PostgreSQL 19 on WebAssembly). Native PostgreSQL performance remains unverified.

## Warm HTTP latency

Mean of 12 round medians per cell, in microseconds. Each round contains 60 serialized requests per endpoint and case. Savings compare folded SQL with the prior fused reader. Negative savings indicate a slowdown.

| Npgsql | Reservations | Conventional C# | Prior | Folded | Savings |
|---|---|---:|---:|---:|---:|
| Default | 0 | 552 | 736 | 679 | 7.8% |
| Default | 8 | 544 | 704 | 650 | 7.7% |
| Default | 512 | 855 | 1,163 | 1,064 | 8.5% |
| Default | 512 random IDs | 897 | 1,147 | 1,083 | 5.5% |
| Auto-prepare | 0 | 449 | 570 | 604 | −5.9% |
| Auto-prepare | 8 | 449 | 577 | 565 | 2.2% |
| Auto-prepare | 512 | 755 | 1,142 | 1,185 | −3.8% |
| Auto-prepare | 512 random IDs | 808 | 1,128 | 1,208 | −7.1% |

The [summary](evidence/summary.json) uses conventional, cohesive (prior) and direct (folded). Only the PostgreSQL adapter DLL differs between the fused services. The [control patch](baseline.patch) disables the fold in a scratch SDK copy. The [trace](evidence/default1/results.json) shows identical Bind messages. Warm protocol checks recorded one Execute per call, with one Parse by default and zero after auto-prepare. The default improvement is consistent with less SQL to transmit and parse. These measurements cannot isolate parsing time.

All 17,280 timed statuses and bodies matched. Additional checks cover missing orders, empty collections, Unicode sorting, row limits, [decoded bounds and fallback](evidence/guard/checked.json) and [public response limits](evidence/boundaries/checked.json).

## What the planner did

The [custom plans](evidence/plans.json) replay live statements with typed parameters after seeding and ANALYZE. Both generated versions produced the same operators, cardinalities, costs and block counts for each input. Each used a Limit above a hash join and nested loop, with 32 shared block hits. Conventional SQL used the same join strategy without the Limit and had 26 hits on its own schema. All six plans recorded zero shared reads. These are single diagnostic executions. Auto-prepared generic plans could differ.

All three services scanned 3,037 reservations, discarding 3,029 to return eight. The next experiment should compare an order ID index on both schemas with larger fixtures and varying selectivity. Another round of alias shortening looks unlikely to help a server that reuses prepared statements.

## Reproduce

From the evaluation checkout with COHESIVE_SDK pointing at the development tree identified in [sdk.json](evidence/sdk.json), including the working changes. The report was generated before final test and documentation edits.
```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
python3.13 -B "$probe/summarize.py" "$probe/sql/evidence"

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --sql --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 guard.py --engine pglite
python3.13 limits.py conditions boundaries --engine pglite
python3.13 runprobe.py conditions default1 --engine pglite
python3.13 runprobe.py conditions prepared1 --engine pglite --prepare
python3.13 runprobe.py conditions prepared2 --engine pglite --prepare
python3.13 runprobe.py conditions default2 --engine pglite
python3.13 plans.py
python3.13 summarize.py .
```

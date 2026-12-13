# PostgreSQL equality and fixed row bounds

**Together, the two changes reduced prepared HTTP latency by 28.8% for eight reservations and 48.0% for 512.** Neither change alone improved the wide case. The combined reader still trailed conventional C# by 0.8% and 15.6% respectively. Default Npgsql calls were slightly slower than before. This experiment used PGlite 0.6.3 (PostgreSQL 19 on WebAssembly). Native PostgreSQL performance remains unverified.

## Warm HTTP measurements

Mean of 20 round medians in microseconds, rounded. [Summary](evidence/summary.json) uses direct for the combined reader. Compare arms within this run because five hosts shared the machine.

| Npgsql | Children | Prior | Equality only | Literal limit only | Both | Conventional C# |
|---|---:|---:|---:|---:|---:|---:|
| Auto-prepare | 8 | 746 | 564 | 703 | 532 | 527 |
| Auto-prepare | 512 | 2,347 | 2,811 | 2,461 | 1,220 | 1,056 |
| Default | 8 | 852 | 850 | 885 | 864 | 663 |
| Default | 512 | 1,482 | 1,483 | 1,478 | 1,519 | 1,220 |

The combined reader beat the prior reader in 19 of 20 paired prepared rounds for eight rows and all 20 for 512. Against conventional C# it won 6 and 4 rounds respectively. With default settings it beat the prior reader in 8 and 9 rounds. These are local measurements under serialized requests. They do not establish throughput or statistical equivalence.

## Why the changes interact

The [prepared plans](evidence/prepared.json) came from EXPLAIN EXECUTE on each live Npgsql statement. With 512 children the prior generic plan scanned 4,103 orders and probed the inventory index 512 times. A literal limit alone left that plan intact. Strict equality alone used the orders primary key but chose a nested loop over materialized inventory, rejecting 32,256 row pairs. Applying both changes allowed a hash join over 64 inventory rows and an indexed root lookup, the same strategy as conventional C#. The [default plans](evidence/default.json) replay typed inputs on the same databases.

The compiler checks presence, nullability and outer-join dependencies for direct operands. It preserves the existing text collation and null-safe operators when absence or null is possible. The unpaged reader embeds its validated maximum plus one using invariant decimal formatting. Here the fixed limit is 2,147,483,647. The overflow check remains in the decoder. Paging retains its own ordering and limits. Runtime inputs remain bound.

## Controls and checks

Each host used the [indexed fixture](../indexes/README.md) with 35,805 reservations, including 4,096 background orders. Only the PostgreSQL adapter DLL differed across the four Cohesive arms. The [equality](nullsafe.patch) and [limit](parameter.patch) controls reverse individual changes in a scratch SDK copy. The verifier checks the captured SQL, binding equality within each limit mode, matched binaries, index use and cardinalities.

Each mode used two blocks of ten rounds, rotating and reversing service order with 30 calls per batch. All 12,000 timed responses matched byte for byte. Untimed checks included independent expectations for missing, empty, Unicode, 1,000 and 1,001 child responses. The [transaction guard](evidence/guard/checked.json) checked eight rows at 344 bytes and rejected either bound reduced by one. All hosts passed [public response limits](evidence/boundaries/checked.json).

## Reproduce

From the evaluation checkout, set COHESIVE_SDK to the development checkout with the [recorded adapter changes](evidence/sdk.json). The test and documentation files were updated after the build.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe:$probe/indexes:$probe/sql"
python3.13 -B "$probe/lowering/compare.py" --verify "$probe/lowering/evidence"
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --lowering --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine pglite
python3.13 -B limits.py conditions boundaries --engine pglite
python3.13 -B compare.py
```

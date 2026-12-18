# Factoring the Order Details projection

**Keep the flat reader as the default.** On a prepared request for 512 children, factoring reduced application CPU, allocated bytes and database traffic below conventional C#. HTTP requests took longer. This is an experimental option for measuring a bandwidth or application CPU tradeoff on a target database.

## Lowering

The SDK's `PrepareWebJson(factorParent: true)` uses the nested mapping to locate the parent identity and fields. The mapping alone cannot prove that two rows with the same identity have the same status. Grouping by the full tuple under C collation keeps inconsistent values visible to the assembler. The original bounded query runs inside the wrapper with the same parameters. The wrapper assigns each source row an ordinal, groups in blocks of 1,024 rows and orders all six child and presence arrays by the same ordinal. The block size bounds array cardinality, while the database can still sort the entire result.

The decoder checks array lengths and counts logical source rows before deduplication. It admits the first row in each group through the ordinary checks, then reads complete children from typed arrays directly into sort tuples. Missing values use the existing scratch row decoder. The writer retains ordinal key order, duplicate checks and canonical reconstruction on failed admission. A finite provider byte budget keeps the sequential reader so oversized values can fail during the read. Individual PostgreSQL array size limits still apply.

## Measurements

| Npgsql | Children | Reader | App CPU µs | Allocated KiB | Result bytes | HTTP µs |
|---|---:|---|---:|---:|---:|---:|
| Auto-prepare | 8 | Conventional | 351 | 6.5 | 576 | 164 |
| Auto-prepare | 8 | Streaming DTO | 366 | 10.8 | 656 | 177 |
| Auto-prepare | 8 | Flat JSON | 365 | 10.2 | 656 | 175 |
| Auto-prepare | 8 | Factored JSON | 409 | 10.3 | 597 | 197 |
| Auto-prepare | 512 | Conventional | 798 | 126.8 | 35,840 | 482 |
| Auto-prepare | 512 | Streaming DTO | 941 | 176.4 | 40,960 | 573 |
| Auto-prepare | 512 | Flat JSON | 895 | 137.1 | 40,960 | 555 |
| Auto-prepare | 512 | Factored JSON | 674 | 119.3 | 26,796 | 927 |
| Default | 8 | Conventional | 413 | 6.6 | 576 | 228 |
| Default | 8 | Streaming DTO | 494 | 11.2 | 656 | 337 |
| Default | 8 | Flat JSON | 488 | 10.6 | 656 | 331 |
| Default | 8 | Factored JSON | 509 | 10.5 | 597 | 429 |
| Default | 512 | Conventional | 891 | 126.8 | 35,840 | 560 |
| Default | 512 | Streaming DTO | 1,065 | 176.8 | 40,960 | 756 |
| Default | 512 | Flat JSON | 1,040 | 137.5 | 40,960 | 731 |
| Default | 512 | Factored JSON | 833 | 119.6 | 26,796 | 1,195 |

For 512 children with auto-prepare, factoring saved 14,164 result bytes (34.6%), 17.8 KiB of managed allocations (13.0%) and 221 µs of application CPU (24.7%) relative to flat JSON. HTTP latency increased 66.9%. With eight children it saved only 59 result bytes and increased prepared HTTP latency by 22 µs.

The [separate replay](../../../../../cohesive_evals/order_details/factor_plans.py) matched the measured SQL and bindings, warmed the prepared statements, then captured one example plan and 24 EXPLAIN ANALYZE executions per reader with node timing off. Both plans used the order index and the same joins. Factoring added a window, a 512-row sort, aggregation and a final sort of one row. Median database execution grew from 229 to 605 µs. The increase is close to the observed 371 µs HTTP penalty. Replay excludes wire transfer and uses separate processes, so the two deltas cannot be equated exactly.

A promising next experiment is to use declared keys and join cardinality to prove that the filtered order determines its status. This could allow a single parent lookup and a separate child projection within one statement, removing the grouping sort. Retain the flat plan when that dependency cannot be established.

[Recomputed summary](evidence/summary.json) · [Prepared samples](evidence/prepared.json) · [Default samples](evidence/default.json) · [Plan replay](evidence/plans.json)

## Method and scope

The comparison used PGlite 0.6.3, PostgreSQL 19 on WebAssembly in separate Node processes on an arm64 Mac. The [native environment check](../cpu/README.md) found Docker socket and shared memory restrictions. Native PostgreSQL timing remains open.

Each mode used four loopback Kestrel hosts on matching [indexed fixtures](../indexes/README.md) with 35,805 reservations. The three Cohesive hosts used identical DLLs and a [startup switch](factor.patch). The evidence labels are `cohesive` for streaming DTO, `flat` for direct JSON and `direct` for factored JSON. The harness checked all 57,600 timed responses against byte references validated with independent expectations. Each host received 3,000 warmup calls before 12 rotating batches of 300 requests per size. Each request used a persistent HTTP connection with one outstanding call.

HTTP time is the mean of batch medians. CPU and allocations use process deltas per request including GC, JIT and amortized counter overhead. Application CPU sums time across threads and excludes the database and HTTP client. The [wire capture](wire.mjs) runs outside timing. Result bytes count complete PostgreSQL DataRow frames from the final SELECT. The separate responseBytes field includes all backend messages, including a one-row SELECT during prepared connection reset.

A [guarded build](evidence/guard/checked.json) rejected generic fallback, counted all 1,025 children across a block boundary, checked the transactional read and tested the seven-row and 343-byte rejection cases. All four hosts agreed at the [HTTP byte boundaries](evidence/boundaries/checked.json). The SDK tests also exercise mismatching parent values, inconsistent duplicates, missing child values and shuffled slots.

## Reproduce

From the evaluation checkout with Python 3.13, Node, .NET 10 and the [development SDK](evidence/sdk.json) at `COHESIVE_SDK`, run the following commands. Use a fresh working directory for each trial.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD"
python3.13 -B "$probe/factor/compare_factor.py" "$probe/factor/evidence" --verify
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --factor --sdk "$COHESIVE_SDK"
cd "$work"
engine=pglite
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine "$engine"
python3.13 -B limits.py conditions boundaries --engine "$engine"
python3.13 -B compare_factor.py results --engine "$engine"
python3.13 -B compare_factor.py results --verify
```

The unverified native path uses `engine=native` with the repository Docker fixture and omits the npm install step, PGlite protocol capture and plan replay.

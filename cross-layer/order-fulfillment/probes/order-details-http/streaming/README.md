# Streaming Order Details and reusing the response DTO

With default Npgsql settings the combined changes reduced 512-reservation latency by **4.4–6.5%** and beat the buffered reader in 30 of 32 paired rounds. The eight-reservation case stayed flat. Large orders still took 30–34% longer than conventional C#. These are local PGlite results.

## Warm HTTP latency

Each cell is the mean of 16 round medians in **µs per complete request**. Positive reductions mean the fused result is faster than the buffered result. The [summary](evidence/summary.json) retains unrounded values and per-step comparisons.

| Auto-prepare | Reservations | C# | Buffered | Streaming | Fused | Reduction |
|---|---|---:|---:|---:|---:|---:|
| Off | 0 | 343.2 | 482.9 | 489.1 | 494.4 | −2.4% |
| Off | 8 | 349.6 | 495.2 | 491.7 | 495.7 | −0.1% |
| Off | 512, sequential IDs | 641.0 | 893.1 | 851.5 | 835.0 | 6.5% |
| Off | 512, random IDs | 609.1 | 851.0 | 817.4 | 813.7 | 4.4% |
| On | 0 | 302.7 | 410.9 | 420.4 | 406.7 | 1.0% |
| On | 8 | 298.0 | 411.8 | 410.4 | 407.9 | 0.9% |
| On | 512, sequential IDs | 554.4 | 974.8 | 979.6 | 916.3 | 6.0% |
| On | 512, random IDs | 541.9 | 917.6 | 948.3 | 907.7 | 1.1% |

Under default settings streaming saved 34–42 µs on large orders. Returning the query DTO saved a further 4–17 µs. With auto-prepare enabled streaming alone was slightly slower on both large fixtures, and the combined result won 24 of 32 paired rounds against buffered execution. Only two launches underpin each setting. Treat small differences cautiously.

## Backend allocations

The strongest result is **62% fewer managed bytes per large read**. Each cell gives KiB allocated per call before HTTP serialization, calculated from the [five batch totals](evidence/allocations/checked.json). All services use default Npgsql preparation here.

| Reservations | C# | Buffered | Streaming | Fused | Reduction |
|---|---:|---:|---:|---:|---:|
| 0 | 2.9 | 24.8 | 24.3 | 24.0 | 3.2% |
| 8 | 4.8 | 33.0 | 27.3 | 27.8 | 15.7% |
| 512, sequential IDs | 113.9 | 450.2 | 214.7 | 171.1 | 62.0% |
| 512, random IDs | 134.2 | 474.7 | 215.3 | 180.3 | 62.0% |

The empty result with one parent still allocates 24.0 KiB in the fused service compared with 2.9 KiB in C#. A useful next measurement is a breakdown of parameter binding, SQL command construction and provider overhead on a query with no children. The current experiment does not establish which of those contributes most.

## What changed

All three Cohesive services share the same [SDK build](evidence/sdk.json), application query, SQL, parameters and public byte limits. The conventional service uses its original locked dependencies. The [query](../../../conditions/cohesive/src/Fulfillment.Application/FulfillmentQueries.cs) already declares the order, reservation identity, stock lookup and child ordering.

| Service | Sample label | Implementation |
|---|---|---|
| Conventional | `conventional` | Unmodified C# application |
| Buffered | `cohesive` | [Compiled projection](../generated/compiled.patch) after decoding all rows |
| Streaming | `stream` | [Construct children during the read](stream.patch), retain the existing application copy and sort |
| Fused | `direct` | [Return the query DTO directly](fuse.patch) using the existing enum converter and HTTP serializer |

The streaming reader reuses a scratch array, keeps the first parent row and builds the final child list. It sorts by ordinal identity and checks repeated keys before returning a result. A late admission failure can reconstruct the mapped prefix from the children for canonical validation without a second database read. This requires pure, value-preserving child constructors. Registration is opt-in. A hidden child key or an unsupported projection keeps buffered execution. HTTP still buffers the final JSON to enforce response limits.

The benchmark uses the fixture's `long.MaxValue` decoded-byte budget. For the supported scalar columns, Npgsql asynchronously fetches one whole row and the adapter uses synchronous typed getters on it. A finite byte budget retains sequential decoding. The [first iteration](incremental/summary.json) used sequential decoding throughout. On its two large fixtures, streaming plus DTO reuse reduced [allocated bytes](incremental/allocations/checked.json) by 19–21%, while the change in mean HTTP latency ranged from a 3.4% increase to a 4.3% decrease. The two iterations ran at different times. Use within-run comparisons for the speed estimates.

## Checks and method

- The [runner](../runprobe.py) launches four isolated services with one persistent HTTP connection each, one outstanding request overall and one database connection per service. After at least 800 calls and three seconds of warmup per service, each launch runs eight rounds with rotated and reversed service order. Each round has 60 requests per fixture per service. Two launches per setting give 16 round medians per cell and 30,720 timed requests overall.
- All response bytes and status codes matched. Checks cover empty and missing roots, UTF-16 ordinal order, the 1,000-row limit and rejection at 1,001. The [byte boundary checks](evidence/boundaries/checked.json) also compare Details and Availability at 1,000,000 and 1,000,001 bytes.
- The [guarded service](evidence/guard/checked.json) fails if canonical fallback occurs on any checked fixture. It exercises a transaction at eight rows and 344 decoded bytes and verifies rejection at seven rows and at 343 bytes. The [protocol capture](evidence/default1/results.json) checks SQL and Bind equality on an untimed eight-row request. The [prepared run](evidence/prepared1/results.json) verifies one Execute and no Parse after warmup.
- The [allocation check](allocations.py) rebuilds disposable hosts with a [measurement loop](allocations.patch) before Kestrel starts. Each case warms for 100 reads and measures five batches of 100 calls to `GetDetails`. Values are median allocated bytes per read from process-wide .NET counters, including Npgsql and any concurrent runtime activity. They exclude HTTP, JSON serialization, the database process and retained heap estimates.
- These are single-client loopback measurements using ASP.NET, Npgsql and PGlite 0.6.3 (PostgreSQL 19.0 in WebAssembly). Docker and native PostgreSQL shared memory were unavailable in the sandbox. The results do not establish native PostgreSQL performance or concurrent throughput.

## Reproduce

Run from the evaluation checkout. Set `COHESIVE_SDK` to the SDK working tree containing the measured changes. The first command after setup checks the saved evidence. The remaining commands use fresh copies outside both repositories.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
python3.13 -B "$probe/summarize.py" "$probe/streaming/evidence"

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --streaming --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 guard.py --engine pglite
python3.13 limits.py conditions boundaries --engine pglite
python3.13 runprobe.py conditions default1 --engine pglite
python3.13 runprobe.py conditions prepared1 --engine pglite --prepare
python3.13 runprobe.py conditions prepared2 --engine pglite --prepare
python3.13 runprobe.py conditions default2 --engine pglite
python3.13 allocations.py --engine pglite
python3.13 summarize.py .
```

For a separate native run, skip npm installation and omit each `--engine pglite` flag. The existing Docker helper requires the local `postgres:17.10-alpine3.24` image. Only the PGlite bridge records protocol messages. To reproduce the earlier incremental decoder, apply [the reverse patch](incremental.patch) in a disposable copy of the measured SDK before preparing the services.

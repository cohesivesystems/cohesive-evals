# Native typed PostgreSQL reads and writes

**Two sibling collections showed the largest median read gap.** At SDK [060e7db1](https://github.com/cohesivesystems/cohesive/commit/060e7db17f81b8ec42c68c1a489b5e2841cd4bd9), the SDK took 72.7% longer and allocated 11.4 times as many bytes per call as hand-written Npgsql in the baseline. Median write gaps were 0.5–2.6%, with 1.8–1.9 times the allocations. These are single-client database operations. The [32-client HTTP comparison](../pooling/README.md) measures a different path with specialized JSON projection.

The [sibling follow-up](../siblings/README.md) profiles this baseline, tests the compiled multi-collection reader and repeats all nine operations after optimizing bounded text decoding.

The [write allocation study](../writes/README.md) isolates typed state construction, compares it with the canonical field path and reruns all nine cases before and after scalar projection.

## Measurements

Both paths issue SQL against the same tables, use ordinary connection pooling and return the same checked result values or concurrency tokens. The [baseline](../matrix-results/summary.json) uses 36 paired rounds per case. Times are medians of batch medians. The change and allocation factor are medians of within-round SDK/C# ratios. The [repeat](../matrix-repeat/summary.json) uses fresh builds, databases and processes.

| Case | C# p50 µs | SDK p50 µs | Paired change | Repeat change | B/call C# | B/call SDK | Paired bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Basket | 90.0 | 112.8 | +30.6% | +38.3% | 2,846 | 10,286 | 3.61× |
| Siblings | 91.6 | 161.1 | +72.7% | +80.4% | 7,740 | 87,987 | 11.37× |
| Optional | 87.6 | 127.3 | +38.0% | +42.5% | 2,559 | 9,291 | 3.63× |
| Nested | 180.9 | 268.0 | +49.5% | +52.1% | 16,566 | 123,428 | 7.45× |
| Page | 84.9 | 146.7 | +64.3% | +70.3% | 2,554 | 9,272 | 3.63× |
| Insert | 215.5 | 224.8 | +0.5% | +3.3% | 2,812 | 5,188 | 1.85× |
| Update | 211.4 | 221.8 | +1.9% | +1.2% | 2,772 | 5,147 | 1.86× |
| Transaction | 348.7 | 353.0 | +2.6% | +2.6% | 5,686 | 10,912 | 1.92× |
| Optimistic | 213.4 | 212.0 | +1.2% | +1.2% | 2,988 | 5,363 | 1.80× |

The one-collection query selected the [compiled projection](https://github.com/cohesivesystems/cohesive/blob/060e7db17f81b8ec42c68c1a489b5e2841cd4bd9/src/adapters/Cohesive.Adapters.Postgres/PostgresNestedProjection.cs#L58). That implementation accepts exactly one collection. The sibling query used general assembly and materialized 24 joined rows into eight lines and three notes. It allocated about 88 KB per call against 7.7 KB for C#. This makes general assembly a profiling priority. Adding a collection also changes the SQL, row count and result size, so this comparison cannot assign the entire difference to assembly.

### What each call does

The [read fixture](Reads.cs) uses the standard typed `Query` API, without a leased session, streaming JSON or HTTP middleware.

- **Basket** returns eight lines in ordinal identity order.
- **Siblings** returns both lines and notes with duplicate elimination after the joins.
- **Optional** uses the same query for a parent with one note and no lines. Separate checks cover a missing parent and a parent with neither collection.
- **Nested** adds a third level of allocation bins under the lines. Both paths compose two set queries over immutable data and group bins in the same application code. One line has no bins. The SDK currently maps scalar child fields. Application code supplies the deeper nesting.
- **Page** uses an indexed unique integer cursor with a bound of eight orders. It rotates through two complete pages, the last three rows and an empty page. A row from another tenant follows the local range.

The [write fixture](Writes.cs) calls the typed repository. **Insert** uses upsert with a new key each time. **Update** uses upsert on an existing row. **Transaction** commits two upserts in one all-or-nothing transaction. **Optimistic** conditionally updates an existing row with its last returned PostgreSQL `xmin`. The timed optimistic case uses successful writes. An untimed stale second write must fail and roll back its predecessor. Independent SQL checks verify every batch’s final values, versions and last token. The fixture checks fresh tokens for every call. It does not measure contention among writers.

## Protocol and evidence

Each collection uses three isolated Linux processes and three PostgreSQL 17.10 databases. Npgsql uses one pooled connector with auto-prepare enabled. Six full warmup rounds per process exercise every case before 12 timed rounds. Each batch has 128 sequential calls, for 82,944 timed operations per collection. Reader order alternates each round and the first case rotates. The [probe](Program.cs) times operation completion, counts process-wide managed allocations and validates results outside timing. Setup, stock resets, validation and final state queries are untimed. The small batches make p99 especially sensitive to pauses.

The [pilot](../matrix-pilot/summary.json) timed one case at a time after one warmup batch. Sibling latency exceeded the nested read that included it, raising a startup and ordering concern. It is excluded from the baseline. Its [original sources and replay](https://github.com/cohesivesystems/cohesive-evals/tree/d28494dcddebc63ba6f91141ba92e39b1f042d00/cross-layer/order-fulfillment/probes/order-details-http) are preserved. Earlier setup attempts rejected incomplete ordering and text evidence for the page and a case-sensitive executable name before collecting successful trials.

The [baseline inputs](../matrix-results/inputs.json) and [repeat inputs](../matrix-repeat/inputs.json) include SDK and binary identities plus compressed trial hashes. Each trial records raw durations, allocated bytes, runtime, projection selection and fixture checks. The [verifier](../../../../../cohesive_evals/order_details/matrix.py) checks source hashes, trial ordering, process settings and every batch before recomputing the report.

## Reproduction

Use Python 3.13 from the evaluation repository root for offline replay.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/matrix-repeat" --study matrix \
  --baseline "$probe/matrix-results"
python3.13 -B "$probe/order/test_prepared.py" -k native_matrix -k relative_regressions -k pooling_evidence
```

For a new collection, point `COHESIVE_SDK` at an SDK checkout. The launcher exports committed HEAD by default. Pass `--revision` to pin a different SDK commit. Use .NET 10, Docker and the [pinned images](../matrix-results/inputs.json). The work directory must be new and outside this checkout.

```sh
work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix \
  --work "$work/native" --baseline "$probe/matrix-results"
```

### Regression checks

The optional `--baseline` check compares candidate/C# ratios. It exits unsuccessfully if **all three trial ratios** exceed the archived median ratio by more than 15% for p50, 25% for p99 or 10% for native allocated bytes. For [HTTP pooling](../pooling/README.md#reproduction) it also checks a throughput ratio loss greater than 10% and omits allocations because of the invalid historical counter. These are initial engineering thresholds chosen for this study. They flag persistent relative changes and cannot detect a slowdown shared equally by both readers. The order performance workflow replays the archived native matrix, write controls and transaction comparisons on relevant eval PRs. It runs without a database or cross-repository credentials. New SDK timings still require a fresh native collection. The HTTP comparison remains on demand.

# Inferring outer join presence in the PostgreSQL reader

**For prepared 512-child reads, inferring join presence cut median HTTP latency by 9–10% versus the [keyed decoder](../keyed/README.md).** It matched conventional C# in database result bytes and allocated 20% less managed memory. Conventional C# remained faster. The option remains off by default until native PostgreSQL measurements are available.

## What changed

Order Details uses two left joins. Its ordinary SQL returns six data columns and two hidden booleans telling the assembler whether the reservation and inventory rows exist. Each true boolean costs five bytes on the PostgreSQL wire, including the field length. Removing both saves 5,120 bytes on this 512-child fixture, taking the result from 40,960 to 35,840 bytes. The HTTP body is unchanged.

The reader already knows which fields are direct projections from each source. If a column is required by the mapped product schema and comes directly from that joined binding, SQL NULL in that column means the join missed. A nullable description would be ambiguous. The compiler needs a separate qualifying field for **every** hidden marker. Otherwise it keeps the original markers. The optimization also requires the [single-parent proof](../keyed/README.md), supported scalar decoders and an unlimited provider byte budget.

```csharp
var read = details.PrepareKeyedWebJson(omitRepeatedFields: false, inferPresence: true);
```

With this choice, the parent is decoded once. PostgreSQL projects the six data columns inside the existing result limit. The first row and incomplete children take the checked path, where the reader reconstructs marker slots from the corresponding field values. For complete children the typed decoder already checks every child for NULL and can skip both boolean reads. The schema must be enforced in the database. This benchmark validates it on startup.

## HTTP measurements

Each pair shows trial one and trial two. Times are in microseconds per request.

| Npgsql | Children | Reader | HTTP | Application CPU | Allocated KiB | Result bytes |
|---|---:|---|---:|---:|---:|---:|
| Auto-prepare | 512 | Conventional C# | 470 / 466 | 792 / 779 | 126.8 / 126.7 | 35,840 |
| Auto-prepare | 512 | Keyed | 540 / 545 | 864 / 850 | 101.2 / 101.2 | 40,960 |
| Auto-prepare | 512 | Inferred presence | 487 / 496 | 799 / 854 | 101.4 / 101.4 | 35,840 |
| Auto-prepare | 8 | Conventional C# | 155 / 153 | 323 / 311 | 6.5 / 6.5 | 576 |
| Auto-prepare | 8 | Keyed | 164 / 166 | 359 / 351 | 9.8 / 9.8 | 656 |
| Auto-prepare | 8 | Inferred presence | 165 / 166 | 365 / 356 | 9.9 / 10.0 | 576 |
| Default | 512 | Conventional C# | 547 / 544 | 862 / 864 | 126.8 / 126.9 | 35,840 |
| Default | 512 | Keyed | 721 / 729 | 1,002 / 1,013 | 101.6 / 101.6 | 40,960 |
| Default | 512 | Inferred presence | 661 / 660 | 918 / 963 | 101.6 / 101.6 | 35,840 |
| Default | 8 | Conventional C# | 231 / 223 | 411 / 397 | 6.7 / 6.6 | 576 |
| Default | 8 | Keyed | 330 / 326 | 486 / 475 | 10.1 / 10.1 | 656 |
| Default | 8 | Inferred presence | 328 / 329 | 476 / 486 | 10.0 / 10.0 | 576 |

For 512 children the inferred reader had lower batch medians than keyed decoding in 23 of 24 prepared pairs and all 24 default pairs. Its prepared latency was still 3.6% and 6.5% above conventional C#. With default Npgsql settings that gap remained about 21%. Application CPU was mixed across the prepared runs. For eight children timing changes versus keyed decoding were below 1% in both modes.

## Database and application profiles

An initial implementation wrapped the bounded query in another SELECT. Its prepared plan introduced a Subquery Scan. The final version removes the two columns at the existing projection and both trial plans retain LIMIT above the hash join. The conventional plan and Cohesive both use the reservation index. On this fixture Cohesive's bitmap heap scan touched 296 shared blocks versus 254 for conventional C#.

The separate prepared-plan replays produced median execution times of 209 and 279.5 µs for inferred presence, 231.5 and 244 µs for keyed decoding and 189.5 and 189 µs for conventional C#. Each replay uses 24 EXPLAIN ANALYZE executions per reader after an example plan. These timings exclude transfer and run independently of the HTTP trial. They show no consistent improvement in database execution.

A separate EventPipe run collected managed stack samples during 6,000 prepared wide requests per reader. Each stack counts at most once per category.

| Reader | Managed samples | Unresolved leaves | NpgsqlDataReader on stack | Any Npgsql frame |
|---|---:|---:|---:|---:|
| Conventional C# | 5,743 | 2,032 | 661 | 702 |
| Keyed | 6,820 | 1,968 | 1,045 | 1,100 |
| Inferred presence | 5,676 | 1,739 | 729 | 800 |

Reader frames appeared less often with inferred presence. These samples include waits and unresolved frames. They cannot attribute the latency change to a precise amount of processor time. A useful next comparison would hold the physical schema fixed across both readers on native PostgreSQL, including the partition and row version columns.

## Scope and verification

Native PostgreSQL profiling remains open. Docker denied access to its socket and the [local PostgreSQL 17.10 bootstrap](../cpu/README.md) could not create shared memory. The benchmark ran real .NET 10 Kestrel hosts with Npgsql over loopback to separate PGlite 0.6.3 processes running PostgreSQL 19 on WebAssembly on an arm64 Mac. The measurements cover serialized HTTP requests on the [indexed workload](../indexes/README.md) of 35,805 reservations.

Both trials used fresh hosts for each Npgsql mode and reader. After 3,000 warmup calls per host, each cell used 12 rotating and reversing batches of 300 requests. All 86,400 timed responses matched byte references checked against independent semantic expectations. The Cohesive arms used identical DLLs, parameters and underlying queries. The [startup switch](provider.patch) changes only the inference option. The evidence uses `decode` for the prior keyed reader and `direct` for inference.

HTTP latency is the median of batch medians. The summaries also include the mean of batch medians and the full range. CPU sums time across application threads and excludes the database and client. CPU and allocation averages include background activity during the batches. Untimed protocol capture counts the final SELECT's DataRow frames, excluding reset traffic. Plan replays and managed stack collection run separately from the timed hosts.

The [guard](evidence/first/guard/checked.json) rejects canonical fallback on missing, empty, shuffled, Unicode and large orders. It also checks the transaction read, the logical row limit and the finite provider byte budget. The [HTTP limits](evidence/first/boundaries/checked.json) agree at 1,000,000 and 1,000,001 bytes for both endpoints. The verifier checks DLL and seed hashes, bindings, column removal, wire sizes, plan shape and timing schedule.

[First summary](evidence/first/summary.json) · [Second summary](evidence/second/summary.json) · [First plans](evidence/first/plans.json) · [Second plans](evidence/second/plans.json) · [Managed samples](evidence/second/stacks/summary.json)

## Reproduce

Run from the evaluation checkout with Python 3.13, .NET 10, Node and the [development SDK](evidence/first/sdk.json) at `COHESIVE_SDK`.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe:$probe/cpu:$probe/factor"
for trial in first second; do
  python3.13 -B "$probe/factor/compare_factor.py" "$probe/provider/evidence/$trial" --verify
done
python3.13 -B "$probe/provider/sample.py" "$probe/provider/evidence/second" --verify
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --provider --sdk "$COHESIVE_SDK"
cd "$work"
engine=pglite
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine "$engine"
python3.13 -B limits.py conditions boundaries --engine "$engine"
for trial in first second; do
  python3.13 -B compare_factor.py "$trial" --engine "$engine"
  python3.13 -B compare_factor.py "$trial" --verify
done
python3.13 -B sample.py second
python3.13 -B sample.py second --verify
```

The unverified native route uses `engine=native` with the repository's disposable Docker fixture and skips the npm install. Protocol capture and SQL replay are specific to PGlite.

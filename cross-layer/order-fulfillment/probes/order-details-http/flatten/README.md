# Flattening the Order Details SQL

**Flattening helped when Npgsql sent the SQL on every request.** The median paired latency fell 24.6% for eight children and 14.1% for 512 compared with the previous Cohesive reader. Auto-prepared requests showed no consistent improvement. Keep the optimization opt-in. For long-lived hosts that prepare this lookup, the evidence favors keeping the earlier reader and investigating work that still happens on every request.

## Warm HTTP results

The first three numeric columns show median batch latency in microseconds across three trials. The last columns show the median percentage change in latency within matched rounds. A negative value means the flattened reader was faster.

| Npgsql | Children | Conventional C# | Previous Cohesive | Flattened Cohesive | Paired vs previous | Paired vs conventional |
|---|---:|---:|---:|---:|---:|---:|
| Default | 8 | 344 | 448 | 341 | −24.6% | +6.4% |
| Default | 512 | 739 | 1,002 | 771 | −14.1% | +7.3% |
| Auto-prepare | 8 | 172 | 188 | 195 | +3.0% | +11.3% |
| Auto-prepare | 512 | 529 | 594 | 598 | +0.5% | +7.6% |

Machine load varied considerably. For example, conventional C# took 615–906 µs across the three unprepared 512-child trials. At eight children the unprepared pooled medians suggest a small lead over C#, yet the flattened reader was faster in only 11 of 36 matched rounds. There is no reliable win over conventional C# here.

Against the previous Cohesive reader, the new SQL was faster in 32 of 36 unprepared rounds for eight children and 29 of 36 for 512. With auto-prepare it won only 15 and 17 rounds respectively. Managed allocations dropped by about 0.4 KiB per request. For 512 children, flattened Cohesive allocated 100.8–101.1 KiB versus 126.7–126.9 KiB for C#. At eight children, Cohesive allocated more, 9.4–9.5 KiB versus 6.4–6.7 KiB.

See the [paired comparison](evidence/comparison.json) and the [first](evidence/first/summary.json), [second](evidence/second/summary.json) and [third](evidence/third/summary.json) trial summaries. Each trial includes raw samples, captured SQL, bindings, replayed plans and the SDK manifest.

## What the compiler changed

The [previous reader](../provider/README.md) proved presence from non-nullable result columns and stopped sending two booleans per row. PostgreSQL still received the two constant parameters and a tree of nested SELECTs. The new pass follows the selected columns back to physical tables, rebinding the join predicates and filters in the SQL expression tree. The reader now projects six fields from one SELECT with two left joins.

```csharp
var read = details.PrepareKeyedWebJson(
    omitRepeatedFields: false, inferPresence: true, flattenJoins: true);
```

The SQL shrank from 6,112 to 791 UTF-8 bytes. The Bind frame carries order ID and partition, down from four parameters. All three readers returned 576 PostgreSQL DataRow bytes for eight children and 35,840 for 512. Conventional C# sends 163 bytes of SQL with a single order ID. Cohesive retains the partition filter, explicit C collations and overflow limit.

The pass requires the original singleton and presence proofs. It preserves the exact retained parameter slots and only drops trailing true constants that supplied the presence markers. Filtered right inputs, computed projections, repeated physical aliases and unsupported expressions keep their existing SQL. Finite provider byte limits use the ordinary bounded reader. The live compiler retains the query tree on eligible artifacts. Persisted artifacts still run their original statement. We did not measure the extra memory retained at initialization.

## Method

Both Cohesive services ran identical Release binaries with an external control file selecting the reader. All three hosts used the same shuffled fixture of 35,805 reservations, matching plain order ID indexes and independent PGlite instances. These runs used the ordinary B-tree to isolate the compiler change. The [covering-index study](../covering/README.md) has a different physical layout.

ASP.NET and Npgsql ran over loopback against PGlite 0.6.3 (PostgreSQL 19 WebAssembly). Native PostgreSQL remains unverified. The WebAssembly engine and socket bridge can affect the cost of parsing, transfer and execution. This experiment measures serial warm latency. It does not establish concurrent throughput or native performance.

Each mode and trial used fresh services with 3,000 warmup requests per host. Twelve rounds rotated and reversed the three readers. Every batch contained 300 serialized requests. All 129,600 timed responses matched a common status and body reference checked against an independent fixture. Separate checks exercised compiled execution without generic fallback, the 1,025-child boundary, finite provider limits, transaction reads, and response sizes of 1,000,000 and 1,000,001 bytes.

Each reported comparison pairs the median of a flattened batch with its control in the same round and takes the median of those 36 ratios. Batches run sequentially. Pairing reduces sensitivity to machine load, but cannot remove it. The ratio of the pooled latency medians can differ from the median paired ratio.

## Reproduce

Use Python 3.13 from the evaluation checkout. Collection also needs .NET 10, Node and the development SDK at `COHESIVE_SDK`. In the evidence, `decode` selects the previous inferred-presence reader and `direct` enables flattening.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe:$probe/cpu:$probe/factor"
python3.13 -B "$probe/flatten/compare_rounds.py" "$probe/flatten/evidence" --verify

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --flatten --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine pglite
python3.13 -B limits.py conditions boundaries --engine pglite
for trial in first second third; do
  python3.13 -B compare_factor.py "$trial" --engine pglite
done
python3.13 -B compare_rounds.py .
python3.13 -B compare_rounds.py . --verify
```

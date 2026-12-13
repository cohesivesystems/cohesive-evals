# Order Details application CPU

For 512 children with Npgsql auto-prepare, direct JSON reduced managed allocations by **39.2 KiB per request**. The two Cohesive paths used essentially the same application CPU. Conventional C# used about 137 µs less CPU. The parent-field experiment below found an allocation cost and inconclusive timing effects.

**Environment.** All measurements used PGlite 0.6.3 (PostgreSQL 19 on WebAssembly) in separate Node processes on an arm64 Mac. The [native attempt](evidence/native-attempt.json) stopped at Docker image inspection because socket access was denied. A separate PostgreSQL 17.10 initdb attempt failed during shared memory creation. The Docker path in this runner remains unverified.

## Untraced service measurements

| Npgsql | Children | Reader | CPU µs/request | HTTP µs | Allocated KiB/request |
|---|---:|---|---:|---:|---:|
| Auto-prepare | 8 | Conventional | 325 | 166 | 6.6 |
| Auto-prepare | 8 | Streaming DTO | 351 | 177 | 10.8 |
| Auto-prepare | 8 | Direct JSON | 356 | 175 | 10.2 |
| Auto-prepare | 512 | Conventional | 794 | 508 | 126.7 |
| Auto-prepare | 512 | Streaming DTO | 932 | 599 | 176.3 |
| Auto-prepare | 512 | Direct JSON | 931 | 590 | 137.1 |
| Default | 8 | Conventional | 447 | 287 | 6.6 |
| Default | 8 | Streaming DTO | 519 | 380 | 11.2 |
| Default | 8 | Direct JSON | 509 | 388 | 10.6 |
| Default | 512 | Conventional | 948 | 647 | 126.8 |
| Default | 512 | Streaming DTO | 1,174 | 893 | 176.8 |
| Default | 512 | Direct JSON | 1,150 | 868 | 137.4 |

[Recomputed summary](evidence/summary.json) · [Prepared samples](evidence/prepared.json) · [Default samples](evidence/default.json)

Each mode used three fresh loopback hosts and the [same indexed layout](../indexes/README.md) of 35,805 reservations. After 3,000 requests per host, each cell had 12 batches of 300 requests. The schedule rotates and reverses service order. Each of the 43,200 timed statuses and response bodies matched. Untimed checks compare with independently generated expectations. The DTO and direct hosts ran the same application binaries with identical captured SQL and bindings. The response strategy is selected at startup by the [JSON probe](../json/README.md).

HTTP time is the mean of batch medians. CPU and allocation columns use process-wide deltas divided by request count. The [diagnostic counters](counter.patch) are compiled only into scratch services. Each interval includes amortized counter overhead, background workers, GC and JIT activity. CPU sums time across threads and can exceed median elapsed latency. It excludes the database process and the HTTP client. Subtracting CPU from elapsed time cannot recover database time.

## Repeated parent fields

The [paired diagnostic](evidence/parent.json) adds two GetString calls and equality checks to each row in the [conventional reader loop](recheck.patch). Both prepared hosts used the same query, dependencies, data and response checks. They alternated order for 16 pairs of 500 requests each.

| 512 children | CPU µs/request | HTTP µs | Allocated KiB/request |
|---|---:|---:|---:|
| Conventional | 846 | 523 | 126.6 |
| Reread ID and status | 852 | 499 | 162.6 |

Allocation increased in all 16 pairs, averaging 36,887 bytes per request, or about 72 bytes per returned row. CPU increased by 6.4 µs on average, with paired changes spanning −281 to +233 µs. This does not establish that repeated parent reads explain the CPU gap. The treatment runs on the conventional reader. It cannot predict savings from changing Cohesive without testing that change directly.

## Managed stack samples

A separate set of prepared hosts processed 6,000 requests each for the wide order between two EventPipe markers after warmup. The analyzer rejects lost events and counts each matching group at most once per managed stack. Categories overlap. These counts include waiting and runtime work. They are unsuitable for attributing percentages of processor time.

| Reader | Managed samples | Unresolved leaves | NpgsqlDataReader on stack | System.Text.Json on stack |
|---|---:|---:|---:|---:|
| [Conventional](evidence/stacks/conventional-samples.json) | 5,917 | 1,889 | 757 | 147 |
| [Streaming DTO](evidence/stacks/cohesive-samples.json) | 7,698 | 2,498 | 1,170 | 424 |
| [Direct JSON](evidence/stacks/direct-samples.json) | 7,567 | 2,360 | 1,109 | 5 |

The next controlled test should target provider decoding. For example, compare the existing direct reader against a version that can prove parent fields invariant, preserving mismatch detection when such a proof is unavailable. Retain the current default until there is a repeatable benefit on native PostgreSQL.

## Reproduce

From the evaluation checkout, with the development SDK identified by [sdk.json](evidence/sdk.json) and .NET 10 installed. The native runner uses the repository Docker fixture and the local postgres:17.10-alpine3.24 image. Node runs the shared layout script for both backends.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe"
python3.13 -B "$probe/cpu/summary_cpu.py" "$probe/cpu/evidence" --verify
work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --profile --sdk "$COHESIVE_SDK"
cd "$work"
engine=native
# For a separate PGlite run, choose engine=pglite and install the packages below.
if [ "$engine" = pglite ]; then
  npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
fi
python3.13 -B guard.py --engine "$engine"
python3.13 -B limits.py conditions boundaries --engine "$engine"
python3.13 -B profile_readers.py measured --engine "$engine"
python3.13 -B parent_cost.py measured --engine "$engine"
python3.13 -B summary_cpu.py measured
```

Each run needs a fresh work directory. Raw traces stay in scratch. The retained evidence includes aggregate stacks, binary hashes, protocol records for PGlite, process deltas and per-request timings.

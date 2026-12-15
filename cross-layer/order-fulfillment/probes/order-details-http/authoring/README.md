# Typed query authoring on PostgreSQL

**Basket follow-up.** The [controlled comparison](basket/README.md) found +0.13% p50 in batches and +0.02% interleaved for concise vs explicit readers. The original ratio alert below did not reproduce in either full repeat.

The [SDK change](https://github.com/cohesivesystems/cohesive/pull/835) lets the same typed filter and line projection serve two different query results. The following declarations replace explicit parameter markers, inverse traversals and key and field assignments in the [original fixture](../matrix/Reads.cs).

```csharp
var items = lines.References(l => l.OrderId, orders).Project(l => new Item(l.Id, l.Units));
var comments = notes.References(n => n.OrderId, orders).Project(n => new Comment(n.Id));
var byId = orders.Where((Header o, string id) => o.Id == id && o.Tenant == "local");
var simple = byId.SingleOrDefault("basket", o => new Basket(o.Id, items.For(o)));
var query = byId.SingleOrDefault("details", o => new Detail(o.Id, items.For(o), comments.For(o)));

var ordered = RelationQuery.Where((Header o, int cursor) => o.Tenant == "local" && o.Number > cursor)
    .Array("page", rows => rows.OrderBy(o => o.Number).Take(8), "Page");
```

The [direct variant](queries.patch) uses the entity mapping convention, sets ordinal text equality for the read table group, declares the unique integer order and takes the paging row budget from `Take(8)`. The byte limit stays at 65,536. Single-parent readers still cap the joined rows at 64. The conventional Npgsql code, calls to `ReadAsync`, fixture data, expected outputs, timing loop and connection settings are identical across arms.

[SDK tests](https://github.com/cohesivesystems/cohesive/blob/9d946c1b3da236e5c9169c131f31640f816b48d5/src/Cohesive.Tests/Postgres/ConciseQueryTests.cs) compare query definition fingerprints for both nested shapes and a page with the original explicit identity projection. The benchmark additionally omits that projection and checks the direct page reader.

## Results

Both arms use [SDK 9d946c1b](https://github.com/cohesivesystems/cohesive/commit/9d946c1b3da236e5c9169c131f31640f816b48d5). The forward pass ran the [explicit declarations](forward/explicit/summary.json) then the [concise declarations](forward/concise/summary.json). The reverse pass ran [concise](reverse/concise/summary.json) then [explicit](reverse/explicit/summary.json). Each arm built its own client and ran three fresh processes with separate databases on Linux in Docker on macOS, PostgreSQL 17.10 and .NET 10.0.13.

A final [matching variant](exact/summary.json) applied [one additional patch](exact.patch) to retain the original page projection and tenant-only text mapping. We ran it after the reverse pass and used the most recent explicit control for the primary comparison. We also checked the result against the first control.

Fifteen trials × nine operations × 12 rounds × 128 calls × two readers = 414,720 timed operations. All four read shapes retained compiled projection. Assertions also cover missing orders, empty collections and rollback of a stale write.

**The matching variant produced identical SQL, query fingerprints and PostgreSQL artifact fingerprints for all four readers.** Compare the [explicit](reverse/explicit/definitions.json) and [matching](exact/definitions.json) outputs. The [direct variant](reverse/concise/definitions.json) changed only the page command and fingerprints. It drops one projection and declares text equality across the read mapping.

Both direct comparisons passed all nine regression checks. Page p99 relative to C# increased by 16.91% and 7.20%, below the 25% alert threshold. The matching variant showed +8.11% against the second control. Page allocation remained about 36% below hand-written C# across the three concise captures.

**The matching variant triggered a basket p50 alert against the second control.** The three trial ratios were 1.372, 1.487 and 1.386 against a limit of 1.369. The same results passed against the first control. The two explicit controls had basket p50 ratios of 1.565 and 1.190. The matching variant measured 1.460. The runs do not establish latency parity or attribute the variation to authoring. This change concerns query definition at setup. No execution speedup is claimed.

Each cell below is the percentage change in the median paired SDK/C# ratio from explicit to concise. Negative means a lower relative cost. Ratios are paired within rounds against C#. The two declarations run in separate processes. A 128-call p99 is the second slowest call.

| Order | Case | p50 | p99 | Bytes |
| --- | --- | ---: | ---: | ---: |
| forward | basket | -18.53% | -8.16% | +0.84% |
| forward | siblings | -10.31% | -4.66% | +0.06% |
| forward | optional | -4.90% | -12.01% | +0.30% |
| forward | nested | -3.19% | +2.41% | +0.17% |
| forward | page | +2.50% | +16.91% | -0.01% |
| forward | insert | -2.32% | -6.19% | -0.11% |
| forward | update | +1.43% | +11.43% | -0.08% |
| forward | transaction | -0.36% | -3.55% | +0.32% |
| forward | optimistic | +1.42% | +3.58% | -0.06% |
| reverse | basket | +5.52% | +4.43% | -0.02% |
| reverse | siblings | +3.56% | +7.90% | +0.02% |
| reverse | optional | -0.46% | -21.33% | +0.05% |
| reverse | nested | +0.40% | +15.41% | +0.03% |
| reverse | page | +7.09% | +7.20% | +0.02% |
| reverse | insert | +1.60% | +0.75% | 0.00% |
| reverse | update | -3.33% | +0.27% | -0.02% |
| reverse | transaction | +0.49% | -9.03% | 0.00% |
| reverse | optimistic | -5.31% | -7.08% | -0.05% |
| exact | basket | +22.65% | +16.75% | -0.81% |
| exact | siblings | +8.22% | +6.62% | -0.09% |
| exact | optional | +3.31% | -0.75% | -0.52% |
| exact | nested | +1.67% | +10.78% | -0.13% |
| exact | page | +4.89% | +8.11% | +0.10% |
| exact | insert | -9.80% | -15.12% | +0.05% |
| exact | update | -0.03% | +5.90% | +0.02% |
| exact | transaction | +3.04% | +1.47% | -0.34% |
| exact | optimistic | -3.74% | -5.42% | +0.02% |

## Replay

From the eval checkout with Python 3.13, replay the archived inputs and regression checks.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
for order in forward reverse; do
    pair="$probe/authoring/$order"
    python3.13 -B "$probe/profile_allocations.py" "$pair/concise" --study authoring-direct --baseline "$pair/explicit"
done
root="$probe/authoring"
python3.13 -B "$probe/profile_allocations.py" "$root/exact" --study authoring --baseline "$root/forward/explicit"
# This checks both controls and requires the exact basket alert on the second one.
python3.13 -B "$probe/order/test_prepared.py" -k authoring
```

For a new run, set `sdk` to a Cohesive checkout with the published revision, Docker and .NET 10 available. The first verified archive pins the SDK for both concise builds. Compare the second concise capture with its own control after collection.

```sh
work=$(mktemp -d)
rev=9d946c1b3da236e5c9169c131f31640f816b48d5
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix --revision "$rev" --work "$work/control"
for label in candidate repeat; do
    python3.13 -B "$probe/profile_allocations.py" "$sdk" --study authoring-direct --baseline "$work/control/results" --work "$work/$label"
done
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix --revision "$rev" --work "$work/reference"
python3.13 -B "$probe/profile_allocations.py" "$work/repeat/results" --study authoring-direct --baseline "$work/reference/results"
# This last command exits nonzero if the regression check fires. The capture remains on disk.
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study authoring --baseline "$work/reference/results" --work "$work/exact"
```

## Inspect the prepared commands

After collection, inspect separate copies of the clients offline. The [inspection patch](inspect.patch) exports SDK metadata before opening any connection and stays outside all timed builds.

```sh
for arm in reference repeat exact; do
    dir="$work/$arm"
    mkdir "$dir/inspect"
    cp "$dir/matrix/"*.cs "$dir/matrix/matrix.csproj" "$dir/inspect/"
    (
        cd "$dir/inspect"
        git apply "$probe/authoring/inspect.patch"
        dotnet build -c Release
        dotnet bin/Release/net10.0/matrix.dll > "$dir/definitions.json"
    )
done
cmp "$work/reference/definitions.json" "$work/exact/definitions.json"
```

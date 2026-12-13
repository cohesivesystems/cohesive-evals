# Covering the Order Details reservation lookup

**A covering index narrowed the prepared 512-child gap to 10–11 µs on vacuumed tables.** Cohesive took 412 µs and conventional C# took 401–402 µs. Both readers benefited. When background updates cleared visibility bits, both went back to bitmap heap scans and lost the benefit. Keep this option explicit for read-heavy deployments.

## Warm HTTP latency

Each cell shows trial one / trial two in microseconds. Each number is the median of eight batch medians. The two hosts used matching index definitions in every comparison.

| Npgsql | Children | Page visibility | Conventional plain | Conventional covering | Cohesive plain | Cohesive covering |
|---|---:|---|---:|---:|---:|---:|
| Auto-prepare | 512 | Vacuumed | 459.6 / 457.2 | 402.4 / 400.9 | 501.0 / 479.8 | 412.2 / 411.9 |
| Auto-prepare | 512 | After updates | 465.6 / 455.9 | 469.6 / 469.6 | 481.1 / 476.7 | 515.0 / 492.0 |
| Auto-prepare | 8 | Vacuumed | 149.1 / 153.6 | 144.6 / 149.5 | 167.2 / 164.3 | 158.7 / 159.1 |
| Auto-prepare | 8 | After updates | 152.5 / 152.6 | 151.4 / 158.6 | 162.3 / 162.2 | 162.0 / 168.8 |
| Default | 512 | Vacuumed | 575.0 / 529.7 | 480.4 / 474.5 | 671.3 / 643.2 | 589.0 / 576.3 |
| Default | 512 | After updates | 548.7 / 537.1 | 541.9 / 553.1 | 667.3 / 640.3 | 651.8 / 651.7 |
| Default | 8 | Vacuumed | 232.6 / 219.5 | 222.3 / 216.0 | 353.4 / 317.6 | 318.8 / 314.0 |
| Default | 8 | After updates | 224.7 / 223.1 | 221.6 / 223.2 | 326.5 / 319.7 | 322.9 / 320.9 |

For vacuumed, prepared 512-child requests the covering index cut Cohesive latency by 14–18% and conventional latency by about 12%. Cohesive allocated 101.2 KiB per request versus 126.5–126.9 KiB. Application CPU was similar at 721–737 µs versus 723–745 µs. CPU includes application process threads and excludes the database. Two trials do not establish the significance of a small residual difference.

## What the plans show

Both hosts used a B-tree on order ID. The covering version also stored reservation ID, SKU and quantity. With 35,805 reservations across 4,102 distinct order IDs the index grew from 344 to 2,280 KiB on each host. The initial shuffled reservation heaps occupied 323 pages for conventional C# and 394 for Cohesive.

| Reservation scan for 512 children | Conventional buffer hits | Cohesive buffer hits | Plan on both hosts |
|---|---:|---:|---|
| Plain, vacuumed | 254 | 296 | Bitmap heap scan |
| Covering, vacuumed | 7 | 7 | Index-only scan, zero heap fetches |
| Plain, after updates | 254 | 296 | Bitmap heap scan |
| Covering, after updates | 258 | 300 | Bitmap heap scan |

These are shared buffer hits for the reservation scan subtree, including its index. All reported scans had zero shared block reads. The experiment isolates cached access costs. It does not measure disk I/O, write latency, sustained concurrency or a typical vacuum cycle.

One phase vacuumed the table so every page was marked all-visible. The other updated one unrelated background row on each original heap page, leaving all measured rows in place. At most three pages were marked all-visible during that phase. This deliberately tests a near worst case for visibility. Even the default protocol retained a roughly 100 µs gap on the vacuumed covering index, so further storage tuning alone looks unlikely to close it.

## Using the SDK

The PostgreSQL schema builder accepts additional mapped selectors as payload columns in initial DDL.

```csharp
schema.Index(domain.Reservations, r => r.OrderId, "reservations_by_order",
    r => r.Id, r => r.Sku, r => r.Quantity);
```

The three-argument form still creates a plain B-tree. An existing index needs an explicit migration. The comparison rebuilt indexes directly in disposable databases on the unchanged [inferred-presence reader](../provider/README.md) and conventional binaries. A separate service run using the new SDK overload checked the actual catalog definition and all eight HTTP cases.

## Method and evidence

Each trial used fresh ASP.NET hosts and Npgsql connections to PGlite 0.6.3 (PostgreSQL 19 WebAssembly) over loopback. Native PostgreSQL remained unavailable. Docker access was denied and native initialization failed to allocate shared memory. Qualify on native PostgreSQL before changing defaults.

Hosts warmed for 3,000 requests each. Each block rebuilt the selected index, ran correctness checks, warmed for 120 more requests and captured both plans outside the timed interval. The vacuumed phase used plain, covering, covering, plain. The updated phase used the reverse order. Trial two reversed the order of phases and preparation modes. Four rounds per block alternated the order of readers and request sizes. Every timed batch contained 150 serial requests. All 76,800 timed responses matched a shared status and byte reference checked against independently generated expected data.

[Summary](evidence/summary.json) includes both plans per measurement, allocation and CPU counters. Raw plans, timings, binary hashes and fixture metadata are available for [prepared one](evidence/first-prepared.json), [prepared two](evidence/second-prepared.json), [default one](evidence/first-default.json) and [default two](evidence/second-default.json). The [SDK manifest](evidence/sdk.json) records the timed build before the schema overload was added.

Run from the evaluation checkout. Verification needs Python 3.13. Fresh collection also needs .NET 10, Node and the development SDK checkout at `COHESIVE_SDK`.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe:$probe/indexes:$probe/cpu:$probe/sql"
python3.13 -B "$probe/covering/study_cover.py" "$probe/covering/evidence" --verify

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --provider --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B study_cover.py results
python3.13 -B study_cover.py results --verify
```

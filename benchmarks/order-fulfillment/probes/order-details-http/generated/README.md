# Compiled Order Details projection

**Compiling the nested DTO projection cut warm HTTP latency by 28–31% for 512 reservations.** It beat generic assembly in all 48 paired large-order rounds. Conventional C# was faster in every round. With eight reservations the observed improvement was just 1–2%.

These results use ASP.NET, Npgsql and PostgreSQL 19.0 in PGlite 0.6.3 over loopback. Docker access and native PostgreSQL shared memory were unavailable in the sandbox. Native PostgreSQL 17.10 and concurrent traffic remain unmeasured.

## Same-build comparison

Each number is the mean of 12 round medians in **µs per complete HTTP request**. Reduction uses the generic column as its baseline.

| Auto-prepare | Reservations | Conventional C# | Generic | Compiled | Reduction |
|---|---|---:|---:|---:|---:|
| Off | 0 | 339 | 485 | 479 | 1.2% |
| Off | 8 | 358 | 507 | 500 | 1.4% |
| Off | 512, sequential IDs | 623 | 1,265 | 889 | 29.7% |
| Off | 512, random IDs | 608 | 1,213 | 839 | 30.8% |
| On | 0 | 277 | 394 | 381 | 3.1% |
| On | 8 | 286 | 415 | 405 | 2.4% |
| On | 512, sequential IDs | 549 | 1,313 | 949 | 27.7% |
| On | 512, random IDs | 540 | 1,305 | 907 | 30.5% |

The [earlier diagnostic](../README.md) compared a handwritten wire DTO reader with the pinned SDK at `b0af008`. This study uses one [development SDK](evidence/sdk.json) in both Cohesive services. Its generic path already benefits from more recent materialization work and the shared text decoder. The application still reorders and copies the typed results into response DTOs. The different baselines and work performed explain why the percentages answer different questions.

- **Generic** uses [the query's canonical assembler](generic.patch) on bounded PostgreSQL observations. It is labeled `cohesive` in the raw samples.
- **Compiled** invokes the normal typed reader. A [startup assertion](compiled.patch) fails if the compiler cannot prepare the projection. The harness retains the label `direct` for this arm.
- **Conventional** uses the unchanged C# service and its locked packages.

All dependency DLL hashes matched across the two SDK services. Only the application DLL differed. Both used the same SQL and Bind messages on the [traced request](evidence/default1/results.json). Their SQL was 8,496 UTF-8 bytes with two joins, versus 163 bytes for C#. Each executed once. [Auto-prepare](evidence/prepared1/results.json) removed the warmed Parse for that request. SQL length alone cannot explain the remaining gap.

## What the compiler does

At registration the adapter binds a single parent's scalar fields, one structural child collection, identities and presence flags to the native output layout. It compiles constructors once. After bounded decoding it verifies parent agreement, checks child presence and field values, sorts by ordinal child identity and collapses consistent duplicates before invoking constructors. Unsupported shapes use the original assembler. Rejected data returns to that assembler on the same snapshot, preserving its diagnostics without replaying the query.

Both arms retain decoded provider rows. For a text field the shared decoder can read a string directly when the remaining budget covers the maximum signed 32-bit wire length. It charges the UTF-8 bytes consumed. Smaller budgets retain incremental decoding. This comparison isolates the projection change with the same decoder in both arms.

The next experiment should separate provider decoding from the application's second sort and DTO copy. Under default preparation the compiled path still spent an extra 231–266 µs on large orders compared with C#. Neither the current trial nor the SQL trace attributes that gap to any one stage.

## Verification

The [paired protocol](../README.md#method-and-checks) uses two launches per setting, six rounds per launch and 60 requests per batch. All 17,280 responses matched. The [summary](evidence/summary.json) is computed from the retained samples. The [HTTP size checks](evidence/limits.json) matched at 1,000,000 bytes and one byte over.

The [untimed service copy](guard.patch) calls a [standalone guard](ReadGuard.cs.in) that calls `RequireCompiledProjection()` on each reader. The SDK rejects a missing projection at setup and throws if a read would enter generic assembly. The guard checks the rejected row and byte bounds through typed exceptions. The [guard run](evidence/guard/checked.json) passed for all eight fixtures, including missing, empty, Unicode, 1,000 rows and 1,001 rows. It also read inside a transaction at exactly eight rows and 344 provider bytes and rejected respective bounds of seven rows and 343 bytes. The archived run used a private callback override in the disposable verification copy. Both versions use the same PostgreSQL adapter DLL as their respective timed service.

The SDK test runs passed 1,351 Relations tests and 270 PostgreSQL tests. The PostgreSQL suite skipped 70 tests requiring additional infrastructure. Coverage includes reordered columns, multiple presence dependencies, consistent and conflicting duplicates, enum values, cancellation, invalid identities and incomplete layouts.

## Reproduce

From the evaluation checkout, regenerate the summary or supply the local SDK checkout containing the changes recorded in the manifest. The scripts use the application project explicitly so the SDK dependencies build in Release.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
python3.13 -B "$probe/summarize.py" "$probe/generated/evidence"

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 runprobe.py conditions default1 --engine pglite
python3.13 runprobe.py conditions prepared1 --engine pglite --prepare
python3.13 runprobe.py conditions prepared2 --engine pglite --prepare
python3.13 runprobe.py conditions default2 --engine pglite
python3.13 guard.py --engine pglite
python3.13 limits.py conditions boundaries --engine pglite
python3.13 summarize.py .
```

For a separate native run with the repository's local Docker image, skip npm installation and omit all `--engine pglite` flags. Only PGlite records protocol traces.

# Order Details command construction

**Empty-order allocations fell 77% and eight-row allocations fell 71%.** The main cost was creating the same 8,496-character SQL string for every call. Reusing it and binding a supported scalar at its compiled position removed 18,920 bytes from command construction. The HTTP measurements show no consistent speedup. Conventional C# remained faster on every fixture average.

See the [native stage profiles](native/README.md) for the later prepared reader, including binding, decoding, ordering and JSON costs. The command measurements below describe an earlier implementation.

## Where the fixed cost went

Median managed bytes per call from the [isolated stages](evidence/allocations/stages.json).

| Stage | Prior reader | Cached SQL | Positional |
|---|---:|---:|---:|
| Create input dictionary | 288 | 288 | 288 |
| General binder alone, as a control | 1,848 | 1,848 | 1,848 |
| Complete command with input supplied | 19,128 | 2,112 | 208 |

The first change saved 17,016 bytes by reusing the bounded SQL and preparing its layout once. The second saved another 1,904 bytes by copying a prevalidated parameter template and updating its runtime slot. The 288-byte input dictionary remains separate. The positional reader bypasses the general binder in this case.

## Complete backend read

Median KiB allocated per `GetDetails` call with default Npgsql settings, excluding HTTP and JSON. Reductions compare positional binding to the prior reader. See the [allocation batches](evidence/allocations/checked.json).

| Reservations | C# | Prior reader | Cached SQL | Positional | Reduction |
|---|---:|---:|---:|---:|---:|
| 0 | 2.88 | 24.00 | 7.35 | 5.47 | 77.2% |
| 8 | 4.76 | 26.21 | 10.05 | 7.72 | 70.6% |
| 512, sequential IDs | 113.72 | 156.88 | 164.06 | 137.85 | 12.1% |
| 512, random IDs | 134.23 | 180.24 | 164.51 | 161.88 | 10.2% |

The empty-order saving of about 19 KB agrees with the isolated command measurements. On large orders, process-wide counters vary more between hosts. In particular, the cached-only sequential run allocated more than the prior reader. Use the synchronous stage counts to estimate fixed costs.

## Warm HTTP latency

The [summary](evidence/summary.json) reports the mean of 16 round medians per cell in **µs per complete request**. Each setting has two fresh process launches. Positive reductions mean the positional reader was faster than the prior reader.

| Auto-prepare | Reservations | C# | Prior reader | Cached SQL | Positional | Reduction |
|---|---|---:|---:|---:|---:|---:|
| Off | 0 | 375.9 | 511.0 | 559.3 | 518.1 | −1.4% |
| Off | 8 | 381.2 | 552.2 | 572.1 | 530.5 | 3.9% |
| Off | 512, sequential IDs | 671.9 | 897.1 | 932.0 | 887.0 | 1.1% |
| Off | 512, random IDs | 674.1 | 884.3 | 906.9 | 867.5 | 1.9% |
| On | 0 | 277.2 | 376.6 | 375.4 | 376.5 | 0.0% |
| On | 8 | 283.4 | 399.1 | 398.3 | 396.7 | 0.6% |
| On | 512, sequential IDs | 551.6 | 884.3 | 883.3 | 883.5 | 0.1% |
| On | 512, random IDs | 536.8 | 882.6 | 876.7 | 880.6 | 0.2% |

The largest observed latency improvement was 3.9% on eight reservations without auto-prepare. With auto-prepare enabled, all four differences were below 1%. The remaining latency gap warrants a native PostgreSQL comparison of database execution and result transfer before further command-binding work.

The PostgreSQL test filter passed 275 tests and skipped 70. The new tests exercise 32 concurrent parameter values on paged and unpaged readers, compare against general binding, and check cancellation, missing, undefined, unknown and ill-typed parameters.

## What changed

Each Cohesive service runs the [same streaming reader and fused HTTP projection](../streaming/README.md). Only the PostgreSQL adapter DLL changes. The [variant manifest](evidence/variants.json) identifies the binaries. The conventional C# service is unchanged.

| Service | Sample label | Work at request time |
|---|---|---|
| Prior reader | `cohesive` | Bind the statement and construct the bounded SQL string |
| Cached SQL | `stream` | Bind the statement and reuse the prepared SQL string |
| Positional | `direct` | Copy a parameter template, bind the input at its compiled position and reuse the SQL string |

The reader now fixes the projection order, SQL and overflow placeholder at registration. It retains the original SQL for a paged query. For one supported scalar input it prepares immutable constants and the overflow value once. Each call receives independent parameter storage and reuses the same defaulting, semantic validation, ordering-domain and provider rules. Other input shapes and byte-array constants use the general binder. Database connections, commands, user values and results remain request-local.

The [traced request](evidence/default1/results.json) has the same 8,496-byte SQL and Bind message for all three Cohesive services, compared with 163 bytes of SQL for conventional C#. Object reuse saves client-side allocation. It leaves the SQL sent on the wire unchanged. [Npgsql auto-prepare](evidence/prepared1/results.json) independently removed the warmed Parse on the sampled request. Each service executed one statement.

## Measurement and verification

- The [stage probe](stages.patch) runs on a separate host copy before HTTP startup. It resolves a delegate to the command factory before measurement, alternates the input for a SQL identity check, and measures synchronous .NET allocations with a fixed empty-order input. Each stage warms for 3,000 calls, then records five batches of 1,000. Command construction includes the chosen binding path and receives an already prepared input dictionary. The standalone general binder is a control, so its count must not be added to the command total.
- The [backend probe](../streaming/allocations.py) uses process-wide .NET counters around complete `GetDetails` calls in separate hosts. Each fixture warms for 100 calls, followed by five batches of 100. These estimates include provider and runtime activity. They exclude the HTTP serializer, database process and any measurement of retained heap.
- The [HTTP runner](../runprobe.py) uses a persistent connection per service with one outstanding request overall. The same fixture and service settings as the [streaming experiment](../streaming/README.md) apply. Each service warms for at least three seconds and 800 requests. Four launches in default, prepared, prepared, default order rotate and reverse the service order over eight rounds of 60 calls per fixture and service.
- All 30,720 timed response bodies and statuses matched. Untimed checks cover missing and empty orders, UTF-16 ordinal order and the 1,000 and 1,001 reservation cases. The [guarded read](evidence/guard/checked.json) verifies a transaction at eight rows and 344 decoded bytes, rejects either bound reduced by one and fails on unexpected generic fallback. The [public byte checks](evidence/boundaries/checked.json) cover Details and Availability at 1,000,000 and 1,000,001 bytes.
- This is a loopback ASP.NET and Npgsql comparison on macOS arm64 with PGlite 0.6.3 (PostgreSQL 19.0 in WebAssembly). Docker and native PostgreSQL shared memory were unavailable in the sandbox. The results do not establish native PostgreSQL performance or concurrent throughput.

## Reproduce

From the evaluation checkout, set `COHESIVE_SDK` to the SDK working tree with the [measured sources](evidence/sdk.json). The preparation script builds the fused host once. It applies [the cached-SQL control](cached.patch) and then [the prior implementation](baseline.patch) in a disposable SDK copy and swaps only the adapter in each copy of the host.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
python3.13 -B "$probe/summarize.py" "$probe/fixed-cost/evidence"

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --commands --sdk "$COHESIVE_SDK"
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

To exercise the unverified native runner in a new directory, skip npm installation and omit each `--engine pglite` flag. The repository Docker helper needs the local `postgres:17.10-alpine3.24` image. Only the PGlite bridge records protocol messages.

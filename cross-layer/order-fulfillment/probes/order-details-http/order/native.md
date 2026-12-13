# Native PostgreSQL qualification for Order Details

**Native timing remains unqualified.** Docker denied access to its socket during inspection of the pinned PostgreSQL image. The [failure record](native-attempt.json) identifies the setup step. A separate local PostgreSQL 17.10 bootstrap with both shared memory settings set to mmap still failed on a 56-byte SysV shared memory request. Neither attempt yielded native measurements.

## Run the native comparison

On a host with Docker access, the local `postgres:17.10-alpine3.24` image, Python 3.13, Node, .NET 10 and the matching development SDK checkout, start in the evaluation repository. Pass the SDK checkout as `COHESIVE_SDK`.

```sh
probe=cross-layer/order-fulfillment/probes/order-details-http
PYTHONPATH="$PWD" python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK"
```

The [launcher](run_native.py) checks the local image, builds all three services, exercises the transaction and size guards, runs three trials in disposable loopback containers, verifies the evidence and prints the summary path. It stops on failure. It never switches engines. Supply `--work` to name a fresh directory outside the checkout. The runner retains raw samples and setup diagnostics.

## How the check works

The disposable benchmark service reads PostgreSQL's `pg_prepared_statements` through the application's single-connection pool immediately before and after timed batches. These queries are outside the timers. The verifier checks that SQL text, parameter types and server identity remain stable. The increase in generic plus custom plan executions must match the count of timed requests for the reader. A prepared statement can use either kind of plan.

The native verifier requires a PostgreSQL 17.10 server identity, a Docker image ID and matching guard and boundary evidence. It compares the two Cohesive readers' SQL and parameter types, application binaries apart from the adapter, fixture seed and index layout. The native route lacks the PGlite bridge's per-message Bind and result-byte capture. The session counters verify prepared executions in aggregate. They do not rule out separate unprepared statements.

## Validation on PGlite

The [validation run](validation/summary.json) used PGlite 0.6.3 (PostgreSQL 19 WebAssembly) and real .NET 10 HTTP hosts. Across all nine sessions, the generic counter rose from 2,997 to 13,797 and the custom counter stayed at five. That accounts for 10,800 timed requests per session and 97,200 in total. Every timed HTTP response matched its status and body reference. Each session's SQL matched the independently captured Parse message.

| Children and ID pattern | Compact ordering vs previous | Compact ordering vs C# | Rounds faster than C# |
|---|---:|---:|---:|
| 8 sequential | −0.1% | +7.1% | 4/36 |
| 512 sequential | −6.5% | −2.1% | 27/36 |
| 512 random hex | −4.1% | −1.4% | 28/36 |

Percentages are medians of within-round HTTP latency ratios. Negative means faster. The improvement over the previous Cohesive reader for 512 children repeated. In the [earlier comparison](README.md), sequential IDs were 4.5% slower than C#. The change in direction between runs makes a general claim of superiority premature.

To verify the saved PGlite measurements and run the synthetic counter tests from the evaluation checkout, use the following commands.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD:$probe:$probe/cpu:$probe/factor:$probe/flatten:$probe/hot"
python3.13 -B "$probe/hot/compare_hot.py" "$probe/order/validation" --engine pglite --verify
python3.13 -B "$probe/order/test_prepared.py"
```

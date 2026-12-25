# Where the eight-line basket spends its extra time

**The largest repeatable cost inside the reader is consuming rows.** With the same SQL, the compiled reader took about 1.7 µs longer in that stage and another 1.1–1.2 µs longer to finish the result. Both differences held in all 36 blocks. Separately, running the generated command through handwritten Npgsql accounted for roughly 3 µs of the end-to-end median gap in the uninstrumented comparison.

Keep [SDK 45289e9d](https://github.com/cohesivesystems/cohesive/commit/45289e9d6e4d52d9f7ad0e66e505a7cffafff341) while testing a faster bounded read loop. The [previous allocation study](../typed/README.md) measured 2,110 versus 2,855 bytes per basket, a 26.1% saving. This study measures latency only. It makes no changes to the SDK, connection resets, projection policy or result limits.

## Uninstrumented comparison

| Paired comparison | Batched p50 | Interleaved p50 | Batched p99 | Interleaved p99 |
| --- | ---: | ---: | ---: | ---: |
| Concise SDK vs C# | +5.15 µs (+6.71%) | +5.82 µs (+8.14%) | +8.85% | +3.52% |
| Raw vs C# | +3.06 µs (+4.32%) | +2.95 µs (+4.18%) | −1.18% | +1.87% |
| Concise SDK vs raw | +1.95 µs (+2.59%) | +2.82 µs (+3.82%) | +6.31% | +6.12% |

[Raw](../cost.patch) executes the actual auto-prepared bounded statement with four parameters using the same handwritten result construction as C#. C# uses its original three-column, one-parameter lookup. The SDK and raw arms return a fourth column for child presence. The SDK validates the shape, enforces budgets and projects the result. The handwritten reader consumes only the first three columns. The fourth arm supplies schema evidence for this fixture and improved SDK p50 by 0.58–0.59%. Both SDK plans used both keys of `orders_pkey` in all [three trials](cost/inputs.json).

## Stage timings

The [client](phases.patch) and [temporary SDK clock](clock.patch) measure the same four boundaries. Each marker is cleared before the next call. Offline replay requires positive durations summing to that call's total. There is one caller, so markers are never shared by concurrent reads. Instrumentation changes the workload. Use the preceding table for end-to-end results.

| Median stage difference | SDK vs raw, batched | SDK vs raw, interleaved | Raw vs C#, batched | Raw vs C#, interleaved |
| --- | ---: | ---: | ---: | ---: |
| Setup through parameter binding | −0.06 µs | +0.13 µs | +0.17 µs | +0.17 µs |
| ExecuteReaderAsync | +0.03 µs | −0.24 µs | +1.28 µs | +2.78 µs |
| Reader returned through final ReadAsync | +1.67 µs | +1.69 µs | +0.08 µs | +0.13 µs |
| Finish through caller return | +1.06 µs | +1.25 µs | −0.04 µs | 0.00 µs |

Execution includes Npgsql, PostgreSQL, transport and resumption. The [clock](phases/inputs.json) cannot distinguish them. Sequential access and ordinary buffering may move work across the execution boundary. The read interval includes SDK column checks and decoding or C# item construction. Finish includes cleanup, ordering and remaining projection work.

For each arm and block, rank calls by **total** duration and average each stage over the same calls from p98.5 through p99.5 inclusive. In that band SDK read time exceeded raw by 5.43 µs batched and 3.53 µs interleaved, and finish by 4.13 and 4.72 µs. Execution varied more, with a positive SDK difference in only 11 and 10 of 18 blocks respectively. These conditional means describe slow calls. They do not decompose p99 or establish a server-side cause.

## Testing the command cost

Both follow-ups use handwritten Npgsql throughout. Changes apply only to fixture SQL prepared before timing. The setup plans in the [summary](summary.json) describe the SDK and schema commands. They do not establish the plans of the rewritten controls.

| Change within the same process | Batched p50 | Interleaved p50 | Faster blocks | Batched / interleaved p99 |
| --- | ---: | ---: | ---: | ---: |
| Four parameters to two | −0.51 µs | −1.07 µs | 29/36 | −5.14% / +0.24% |
| Four parameters to one | −1.31 µs | −1.17 µs | 31/36 | −1.64% / −0.84% |
| Compact SQL vs generated SQL | −1.11 µs | −1.67 µs | 34/36 | +0.65% / +1.41% |
| Padded C# vs C# | +0.78 µs | +1.20 µs | 1/36 | −4.01% / +0.57% |

The [parameter control](binds.patch) reuses the tenant parameter and substitutes TRUE for the fixed presence witness. The one-parameter control also substitutes the fixture tenant. Its p50 still exceeded C# by 7.35% and 8.28% in [that run](binds/inputs.json). These substitutions can affect planning as well as binding. An [initial setup failure](setup-failure.json) occurred before measurements because the harness also required four parameters on the three-parameter schema reader. The corrected check applies only to the measured SDK statement.

The [compact control](length.patch) uses 300 characters instead of 2,549 while keeping all four parameters, both equality checks, the outer join, nullable witness and 65-row bound. It also changes query structure and column aliases. A separate [length control](length/inputs.json) adds only trailing spaces to the 110-character C# query to match the generated length. It slowed p50 in 35 of 36 blocks. Neither test isolates a specific provider operation. Compact SQL did not improve paired p99 in either schedule.

## Method and replay

Four probes × three fresh Linux processes and PostgreSQL 17.10 databases × 12 measured blocks × 24 reader orders × 128 calls × four arms gives **1,769,472 checked calls**. Each process runs .NET 10.0.13 with one resetting pooled connector and auto-prepare. Two warmup blocks precede alternating batched and interleaved blocks. Every result must match the expected eight sorted items. This is a single-caller native study.

Compute medians and nearest-rank p99 from 3,072 calls per arm per block, then take the median of the 18 paired ratios or differences per schedule. Independently computed medians need not add up. C# interleaved p50 ranged from 64.30 to 91.82 µs across probes. Compare arms only within a probe. The three processes are independent replicates, while blocks within a process share runtime state.

From the eval repository root with Python 3.13, replay the archives and optionally collect fresh ones in a new external directory. Collection requires Docker, .NET and a Cohesive checkout containing the pinned commit.

```sh
probe=cross-layer/order-fulfillment/probes/order-details-http
basket=$probe/authoring/basket
export PYTHONPATH=$PWD
python3.13 "$probe/profile_allocations.py" "$basket/latency" \
  --study basket-latency --baseline "$basket/typed/explicit"
python3.13 "$probe/profile_allocations.py" "$SDK" \
  --study basket-latency --baseline "$basket/typed/explicit" --work "$NEW_WORK"
```

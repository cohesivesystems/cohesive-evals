# Reading bounded UTF-8 text from the Npgsql column stream

This report covers SDK `391d19e9`. The [size sweep and fix](../page-sizes/README.md) cover the later revision `17eb5c86`.

[SDK #816](https://github.com/cohesivesystems/cohesive/pull/816) cut median row-loop time by 4.9% with repeated tenants and 4.7% with distinct tenants. Whole-page p99 changed +0.66% and −0.11%, respectively, against the merged SDK. Neither workload showed a consistent end-to-end gain.

## The removed work

The [distinct ID profile](../page-wire/README.md) identified opening, reading and disposing the column stream as the largest local interval in every trial. The old reader also asked for the wire length using `GetBytes` with a null buffer immediately before opening that stream. In [Npgsql 10.0.3](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/NpgsqlDataReader.cs#L1412-L1430) this positions the field again. [The provider's stream](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/Internal/PgReader.cs) already carries the length.

The [candidate](https://github.com/cohesivesystems/cohesive/blob/391d19e9198e2f11009e3945b68366321d7e6df1/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs) uses the positioned stream for both length and asynchronous transfer. An eight-row page under the normal 65,536-byte budget avoids 16 separate length probes. The number of column streams stays the same. If less than 128 bytes remain, an early probe preserves the ability to retry a rejected short field. Each payload is charged before copying, including a repeated string. No changes to generated SQL, connection lifetime, auto-prepare or pool resets.

Opening the sequential stream changes how the reader handles text larger than its scratch buffer. It now reads up to 8 KiB into cleared pooled storage and streams larger values through a strict UTF-8 decoder. The [native tests](https://github.com/cohesivesystems/cohesive/blob/391d19e9198e2f11009e3945b68366321d7e6df1/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) cover byte-limit rejection, cancellation, boundaries, leading U+FEFF, a multibyte ending and reading the following column. The timings below cover **short fields only**. They do not measure allocations or speed for those larger values.

## Comparing readers in one process

Each trial interleaves four readers on one single-connector pool. `direct` is the candidate [391d19e9](https://github.com/cohesivesystems/cohesive/commit/391d19e9198e2f11009e3945b68366321d7e6df1), `pooled` is the merged baseline [dadc2ea6](https://github.com/cohesivesystems/cohesive/commit/dadc2ea6948838280efb9b50ecfe5a71818d8699), `folded` is the pre-reuse control [36bad54a](https://github.com/cohesivesystems/cohesive/commit/36bad54a5189828a7d5fee1747c1835b56d7b740) and `csharp` is hand-written Npgsql. All SDKs use the Task-based page API. The SDK commit after the candidate updates only the adapter README.

The original workload has distinct IDs and a repeated tenant. The [all-distinct control](../page-wire/distinct.patch) changes each tenant and excludes the sentinel with an inequality. We compare implementations on the same workload. A difference between workloads can also reflect the filter change.

### Row loop

The [SDK clocks](../loop-pair/sdk.patch) and [client clocks](../loop-pair/profile.patch) run from reader acquisition through the final advance. C# constructs DTOs inside this interval. The SDK projects afterward. Changes and wins compare the candidate directly with the merged SDK within each round.

| Workload | p50 change | p50 wins | p99 change | p99 wins | p99 change by trial |
| --- | ---: | ---: | ---: | ---: | --- |
| [Repeated tenant](repeated/loops/summary.json) | −4.89% | 106/108 | −3.21% | 62/108 | −9.33%, +2.15%, −4.09% |
| [Distinct tenants](distinct/loops/summary.json) | −4.74% | 105/108 | −6.10% | 68/108 | +0.83%, −8.13%, −6.13% |

The p50 result held across both workloads. The p99 effect varied more and reversed in one trial of each workload.

### Whole pages

| Uninstrumented workload | p50 vs merged | p99 first three | p99 next three | p99 all six | p99 wins vs merged | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Repeated tenant](repeated/crossover/summary.json) | −0.07% | +1.49% | −0.40% | +0.66% | 103/216 | +2.13% |
| [Distinct tenants](distinct/crossover/summary.json) | −0.14% | −0.52% | +0.51% | −0.11% | 108/216 | +4.37% |

Each confirmation group reversed the sign of the initial p99 result. Both whole-page comparisons are close to even. The candidate was 3.38% and 3.48% above C# at p50. The merged reader was 2.42% and 4.01% above C# at p99, respectively. All comparisons use paired ratios directly, so subtracting two gaps relative to C# does not reconstruct the paired SDK comparison.

## Allocation and matrix controls

All nine cases passed the native regression checks. The [candidate matrix](native/summary.json) measured 1,634 B/page against 2,552 for C#, 36.0% less in paired rounds (36/36 lower). The [baseline matrix](../page-wire/native/summary.json) measured 1,637 B/page. The difference of a few bytes is small relative to the saved allocations.

The standalone matrix recorded +7.97% p50 and +11.08% p99 relative to C# for repeated-tenant pages. Baseline p99 in its own process was +5.65% relative to C#. These block measurements are sensitive to run conditions. The interleaved comparisons above put both revisions in the same process and are the direct test of the code change.

## Reproduction

One serial Linux caller ran in Docker on macOS with PostgreSQL 17.10, Npgsql 10.0.3 and .NET 10.0.13. The diagnostic and whole-page trials use fresh processes and databases, eight warmup rounds and 36 timed rounds per trial. Each reader appears equally often in each position for every cursor. Cursors 512, 1021, 1024 and 0 return 8, 3, 0 and 8 rows, respectively. All lengths, orders and values are checked. Each row study checked 221,184 timed pages across three trials. Each whole-page study checked 442,368 across six trials. Results use medians of within-round ratios. Rounds in the same process are correlated.

From the eval checkout root with Python 3.13, replay the pinned evidence offline. For new trials set `sdk` to a Cohesive checkout containing the commits above and install Docker and .NET 10.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k stream_page
work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --revision 391d19e9198e2f11009e3945b68366321d7e6df1 --baseline "$probe/page-wire/native" --work "$work/matrix"
for study in stream-pair stream-distinct-pair stream-cross stream-distinct-cross
do
    python3.13 -B "$probe/profile_allocations.py" "$sdk" --study "$study" \
        --baseline "$work/matrix/results" --work "$work/$study"
done
```

# Reusing buffered strings in typed PostgreSQL reads

**Page allocation fell from 1.897× to 1.779× hand-written Npgsql.** The two runs saved 303 and 304 bytes per page, or 6.3% of SDK allocation and about 13% of the excess over C#. The paired page p50 and p99 gaps widened in both runs.

The [latency follow-up](../decoder/README.md) separates command time from decoding and compares three SDK revisions within each round.

## Why two strings were allocated

The [scalar study](../scalars/README.md) removed a task from each text field. The [probe](../scalars/probe/summary.json) still measured 304 bytes of string copies per page. At 4.75 rows per call with two short text fields each, that predicted a saving of 9.5 × 32 bytes.

The [Npgsql 10.0.3 column reader](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/Internal/PgReader.cs) already decodes a buffered field into a string. Cohesive used to copy its characters into pooled segments and allocate the same string again. The [prepared reader](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/PreparedTextReader.cs) can return the original string when read to the end from position zero.

[SDK 565be252](https://github.com/cohesivesystems/cohesive/commit/565be2522cd24995009c639c678e6a5bc50bd26f) awaits the column header and checks the wire length without consuming the field. The bounded decoder reuses the prepared reader's string only when the wire length fits the remaining budget. Npgsql returns a `StreamReader` for unbuffered text. Streams and values outside the length check keep the incremental asynchronous decoder. This distinction depends on the pinned provider and should be rechecked on upgrade.

The actual charge uses strict UTF-8 for the decoded value across the whole result. For example, two Latin-1 `é` fields cost one byte each on the wire and four bytes together in UTF-8. The [native tests](https://github.com/cohesivesystems/cohesive/blob/565be2522cd24995009c639c678e6a5bc50bd26f/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) verify that a three-byte budget rejects the second field. They also cover empty and null fields, cumulative limits across rows, Unicode spanning provider buffers and recovery after mid-field rejection.

## Native runs

The [typed query](../matrix/Reads.cs) uses a 65,536-byte budget and ordinary pooling on PostgreSQL 17.10 in the Linux Docker VM. One client cycles through cursors returning 8, 3, 0 and 8 rows. The control and two independent candidate collections each run the full [nine-case matrix](../matrix/README.md) in three fresh processes with separate databases. Each trial warms up for six rounds, then alternates reader order over 12 paired rounds of 128 operations per reader and case. In total, the matrix checked 248,832 operations including 27,648 pages.

Each absolute value is the median of 36 batch measurements. The relative gaps use medians of the 36 within-round SDK/C# ratios, which can differ from ratios of the displayed medians.

| Run | C# / SDK B per page | Paired bytes | C# / SDK p50 µs | Paired p50 gap | C# / SDK p99 µs | Paired p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Control d5f1783e](control/summary.json) | 2553.6 / 4844.5 | 1.897× | 134.4 / 145.7 | +5.0% | 297.1 / 298.0 | +5.6% |
| [New 565be252](native/summary.json) | 2552.9 / 4541.6 | 1.779× | 151.3 / 158.7 | +7.7% | 325.9 / 348.8 | +7.8% |
| [Repeat 565be252](repeat/summary.json) | 2552.2 / 4540.3 | 1.779× | 121.2 / 131.7 | +7.4% | 243.3 / 286.4 | +10.6% |

Both collections passed the [regression checks](../matrix/README.md#regression-checks) against the fresh control and [earlier archive](../scalars/native/summary.json). The check requires all three trial ratios to cross the threshold. It does not exclude smaller changes. Page p99 went from 5.6% above C# to 7.8% and 10.6% above it. Absolute times moved up in the first run and down in the repeat for both readers. These runs establish an allocation saving without a page latency win.

### Effects across the matrix

| Case | Control SDK B/call | New SDK B/call | Repeat SDK B/call |
| --- | ---: | ---: | ---: |
| basket | 6487.1 | 5976.5 | 5973.6 |
| siblings | 14732.5 | 12429.9 | 12431.1 |
| optional | 4303.1 | 4239.4 | 4239.1 |
| nested | 27605.8 | 23513.9 | 23513.4 |
| page | 4844.5 | 4541.6 | 4540.3 |
| insert | 5189.1 | 5189.1 | 5187.6 |
| update | 5149.6 | 5149.6 | 5149.6 |
| transaction | 10921.2 | 10921.6 | 10920.4 |
| optimistic | 5365.6 | 5364.2 | 5364.9 |

The larger text-heavy reads benefited most in absolute bytes. The sibling case saved about 2.30 KB per call and the nested case saved 4.09 KB. The sibling p50 gap fell from 49.2% to 33.2% and 32.8%. Write allocation changed by less than two bytes per call.

## Where the saving came from

The existing [materialization diagnostic](../materialization/profile.patch) checks 16,384 pages per reader and revision in separate processes, for 65,536 profiled calls outside the timing runs. The [replay](../../../../../cohesive_evals/order_details/matrix.py) checks the pinned SDK and client inputs, projection strategy and process counters.

| SDK allocation source | [Before](before/sdk.json) | [After](after/sdk.json) |
| --- | ---: | ---: |
| String samples in Npgsql text reader creation | 48 | 53 |
| String samples in the bounded copy | 68 | 0 |
| Total sampled scalar reads, B/page | 1,060 | 650 |

The [before](before/summary.json) and [after](after/summary.json) tick weights agreed with process allocation within 0.7% for both readers. Individual allocation sites are sampled, so zero means no observed ticks. The native counters above establish the size of the saving. The original Npgsql string is still needed for the DTO.

## Reproduce

From the eval root, replay the saved trials and both profiles offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/strings"
python3.13 -B "$probe/order/test_prepared.py" -k buffered_text
python3.13 -B "$probe/profile_allocations.py" "$study/before" --study materialization --baseline "$study/control"
python3.13 -B "$probe/profile_allocations.py" "$study/after" --study materialization --baseline "$study/native"
for run in control native repeat; do
  python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study matrix
done
```

To apply [regression checks](../matrix/README.md#regression-checks) add `--baseline "$study/control"` or `--baseline "$probe/scalars/native"` to a candidate replay. For new runs use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both commits. Each diagnostic exports the SDK revision recorded by its matching run.

```sh
work=$(mktemp -d)
old=d5f1783e0b215b7223118178a38bef31f9efd793
new=565be2522cd24995009c639c678e6a5bc50bd26f
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$old" --work "$work/control"
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study materialization --baseline "$work/control/results" --work "$work/before"
for run in native repeat; do
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$new" --work "$work/$run"
done
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study materialization --baseline "$work/native/results" --work "$work/after"
```

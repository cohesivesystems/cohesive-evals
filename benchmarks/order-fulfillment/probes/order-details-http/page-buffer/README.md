# Bounded UTF-8 decoding without StreamReader

[SDK #821](https://github.com/cohesivesystems/cohesive/pull/821) removed the per-field `StreamReader` above 8 KiB. **A single large text field now saves 3,039–3,270 B per page** against the merged reader. The new reader also allocated less than hand-written C# in every paired round for those six cases. At 8,193 bytes, the allocation gap to C# reversed for both ASCII and multibyte text.

The [constructor probe](../page-reader/README.md) measured 3,280 B per streamed field on [merged SDK fda77784](https://github.com/cohesivesystems/cohesive/commit/fda7778420346d45f5b7f49b1a2f06acfeed7d5f). The [candidate 7a561c6c](https://github.com/cohesivesystems/cohesive/commit/7a561c6cfcde98f76fff06ae00801e54de949a56) checks the wire length against the remaining budget and reads exactly that many bytes asynchronously. A strict decoder carries incomplete UTF-8 characters across 8 KiB reads. It writes into pooled character segments, then copies the result into the final string. The reader clears rented buffers and charges the exact length once. The decoder state, segment list and final string still allocate.

## Single-row pages

[Three trials](sizes/summary.json) used the [same size fixture](../page-sizes/profile.patch) with unmodified SDK binaries. Each block fetched 128 one-row pages. The client checked every ID, tenant and number. The largest ID uses the full 65,536-byte page budget with the five-byte tenant and four-byte number. The ASCII fixture repeats `x`. The multibyte fixture repeats `π` with one trailing ASCII byte for odd widths. These strings compress well in PostgreSQL.

| Text | ID bytes | Merged B/page | New B/page | C# B/page | B saved vs merged | Allocation vs merged | Allocation vs C# | Mean time vs merged |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ASCII | 128 | 2,454 | 2,454 | 3,030 | 0 | +0.00% | -19.03% | -0.55% |
| Multibyte | 128 | 2,132 | 2,131 | 2,900 | 0 | -0.01% | -26.50% | +1.20% |
| ASCII | 129 | 1,664 | 1,681 | 2,464 | +1 | -0.08% | -31.55% | +1.42% |
| Multibyte | 129 | 1,469 | 1,466 | 2,234 | +2 | -0.10% | -34.35% | +1.65% |
| ASCII | 1,024 | 3,386 | 3,385 | 4,152 | +1 | -0.02% | -18.43% | +0.69% |
| Multibyte | 1,024 | 2,359 | 2,363 | 3,130 | -4 | +0.15% | -24.47% | +0.37% |
| ASCII | 4,096 | 9,529 | 9,529 | 10,298 | 0 | +0.00% | -7.47% | +0.42% |
| Multibyte | 4,096 | 5,430 | 5,433 | 6,200 | -1 | +0.03% | -12.37% | +0.16% |
| ASCII | 8,192 | 17,931 | 17,920 | 19,019 | 0 | +0.00% | -5.71% | -0.80% |
| Multibyte | 8,192 | 9,747 | 9,735 | 10,827 | -9 | +0.09% | -10.12% | +0.23% |
| ASCII | 8,193 | 21,285 | 18,252 | 19,028 | +3,039 | -14.27% | -4.07% | +1.67% |
| Multibyte | 8,193 | 13,023 | 9,890 | 10,819 | +3,135 | -24.12% | -8.49% | -0.90% |
| ASCII | 16,384 | 37,520 | 34,372 | 35,424 | +3,145 | -8.38% | -2.96% | +1.24% |
| Multibyte | 16,384 | 21,172 | 17,927 | 19,008 | +3,245 | -15.33% | -5.68% | -3.93% |
| ASCII | 65,527 | 136,399 | 133,220 | 133,803 | +3,174 | -2.33% | -0.44% | -8.29% |
| Multibyte | 65,527 | 70,459 | 67,190 | 68,123 | +3,270 | -4.64% | -1.37% | -13.96% |

Each reader column gives the median allocated bytes per page. Savings use the median of paired differences. Percentages use the median of paired ratios across 36 rounds per case. The process-wide allocation counter includes continuations and can include background allocations. Timing measures the mean per page in each block. This sweep cannot estimate p99.

- All 216 large-field rounds allocated less than both controls. Through 8,192 bytes the allocation change against the merged SDK stayed within 0.16%.
- The 8,193-byte ASCII case took 1.67% longer, with higher block means in all three trial medians. At 65,527 bytes, time fell 8.29% for ASCII and 13.96% for multibyte text. Both improvements held in each trial.

## Short-page controls

The [nine-case native matrix](native/summary.json) passed the regression checks against the [merged matrix](../page-reader/native/summary.json). The page case allocated 1,638 B against 2,559 B for C# (36.0% less across paired rounds). Its p50 and p99 were 3.81% and 4.64% above C#. These pages exercise the short-field path.

The following comparisons interleave the SDKs on the same connection pool to measure changes against the merged SDK directly. The original workload has distinct order IDs and a repeated tenant. The [distinct control](../page-wire/distinct.patch) also varies the tenant and changes the filter. Each comparison is within one workload.

| Tenant | p50 vs merged | p99 first three | p99 next three | p99 vs merged, all six | p99 wins vs merged | p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Repeated](repeated/summary.json) | -0.21% | -0.08% | +0.48% | +0.24% | 104/216 | +2.90% |
| [Distinct](distinct/summary.json) | -0.03% | -0.13% | +0.20% | +0.10% | 107/216 | +3.28% |

Both p99 comparisons changed direction between the first and second sets of three trials. The paired results show no consistent short-page latency benefit or penalty. The remaining gap to C# is specific to these short-page measurements.

## Method and reproduction

One serial Linux caller in Docker on macOS used PostgreSQL 17.10, Npgsql 10.0.3 and .NET 10.0.13 with normal connection resets. All readers shared a single-connector pool within each comparison. Each trial started a fresh process and database. Paired rounds within a trial are correlated. These runs do not measure HTTP latency or concurrency.

- The size sweep rotated three readers over eight widths and two alphabets, with three warmups and 12 measured rounds per case in each trial. There were 221,184 checked timed pages. The arms were `merged` (fda77784), `direct` (7a561c6c) and `csharp` (hand-written Npgsql).
- Each short-page comparison ran six trials of eight warmups and 36 measured rounds, rotating four readers over cursors 512, 1021, 1024 and 0. These return 8, 3, 0 and 8 rows. Each workload checked 442,368 timed pages. Here `pooled` is fda77784 and `folded` is the historical [dadc2ea6](https://github.com/cohesivesystems/cohesive/commit/dadc2ea6948838280efb9b50ecfe5a71818d8699) control.

Replay offline with Python 3.13 from the eval root.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k page_buffer
```

For fresh runs set `sdk` to a Cohesive checkout containing the pinned commits and provide .NET 10 and Docker. The [constructor diagnostic](../page-reader/README.md) has separate reproduction steps.

```sh
work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --revision 7a561c6cfcde98f76fff06ae00801e54de949a56 --baseline "$probe/page-reader/native" --work "$work/native"
for study in page-buffer buffer-cross buffer-distinct-cross; do
    python3.13 -B "$probe/profile_allocations.py" "$sdk" --study "$study" \
        --baseline "$work/native/results" --work "$work/$study"
done
```

# Allocation across bounded PostgreSQL text sizes

The [initial stream change](../page-stream/README.md) avoided redundant length probes for short fields. It also changed how the reader finished larger fields after opening a sequential stream. The original performance fixture had short IDs, so it missed a large allocation regression immediately above 8 KiB.

## What changed

In [391d19e9](https://github.com/cohesivesystems/cohesive/commit/391d19e9198e2f11009e3945b68366321d7e6df1), fields above 8 KiB used `StreamReader.ReadToEndAsync`. At 8,193 ASCII bytes this version allocated 53,964 bytes per page versus 21,255 on the merged SDK (+153.8% by paired ratio). At 65,527 ASCII bytes the paired allocation penalty was 106.3%.

[17eb5c86](https://github.com/cohesivesystems/cohesive/commit/17eb5c869e1b9d4e6b73db66691d80905e221ded) checks the full length against the remaining byte budget before reading. Above 8 KiB the existing bounded decoder now fills pooled character segments, charging decoded UTF-8 bytes once. The reader checks the budget delta against the stream length. The operation remains asynchronous. The 128-byte scratch path and cleared temporary buffer through 8 KiB remain in use.

## Measurements

Each number is allocated bytes per single-row page, rounded to the nearest byte. The [initial](before/summary.json) and [fixed](after/summary.json) sweeps each compare against [dadc2ea6](https://github.com/cohesivesystems/cohesive/commit/dadc2ea6948838280efb9b50ecfe5a71818d8699) in their own process. The change columns are medians of within-round ratios versus that sweep's merged reader. Differences between the two candidate columns are descriptive, since the two candidates ran separately.

| Text | ID bytes | Initial | Initial vs merged | Fixed | Fixed vs merged | Merged in fixed run | C# in fixed run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ASCII | 128 | 2,454 | 0.00% | 2,453 | 0.00% | 2,453 | 3,028 |
| Multibyte | 128 | 2,134 | +0.06% | 2,129 | 0.00% | 2,130 | 2,897 |
| ASCII | 129 | 1,689 | -0.01% | 1,594 | -0.07% | 1,593 | 2,359 |
| Multibyte | 129 | 1,472 | 0.00% | 1,464 | -0.06% | 1,464 | 2,233 |
| ASCII | 1,024 | 3,389 | +0.04% | 3,385 | 0.00% | 3,384 | 4,151 |
| Multibyte | 1,024 | 2,361 | -0.03% | 2,358 | -0.04% | 2,357 | 3,123 |
| ASCII | 4,096 | 9,527 | 0.00% | 9,526 | 0.00% | 9,525 | 10,294 |
| Multibyte | 4,096 | 5,430 | -0.03% | 5,430 | -0.01% | 5,431 | 6,198 |
| ASCII | 8,192 | 17,882 | -15.83% | 17,880 | -15.88% | 21,260 | 19,009 |
| Multibyte | 8,192 | 9,744 | -25.12% | 9,708 | -25.52% | 13,017 | 10,818 |
| ASCII | 8,193 | 53,964 | +153.84% | 21,285 | -0.04% | 21,286 | 19,011 |
| Multibyte | 8,193 | 29,731 | +128.51% | 13,016 | 0.00% | 13,014 | 10,824 |
| ASCII | 16,384 | 86,350 | +130.17% | 37,528 | -0.01% | 37,527 | 35,424 |
| Multibyte | 16,384 | 37,893 | +78.99% | 21,177 | +0.01% | 21,173 | 19,011 |
| ASCII | 65,527 | 281,232 | +106.29% | 136,382 | 0.00% | 136,372 | 133,829 |
| Multibyte | 65,527 | 151,312 | +114.76% | 70,457 | 0.00% | 70,457 | 68,121 |

The fixed reader was within 0.04% of the merged SDK for all six cases above 8 KiB. At exactly 8 KiB it allocated 15.9% less for ASCII and 25.5% less for multibyte text. All cases through 4 KiB were within 0.1% of the merged reader.

A boundary remains. At 8,193 bytes the SDK switches to streaming and allocates 12.0% more than C# for ASCII and 20.3% more for multibyte text. At 65,527 bytes those gaps narrow to 1.9% and 3.4%. This is consistent with the pre-PR reader. The paired mean-time change against the merged SDK ranged from −1.59% to +2.01% across the 16 cases. These block timings cannot resolve tail latency.

The [fixed nine-case matrix](native/summary.json) passed the original checks. Its standard short-page workload measured 1,634 B/page versus 2,553 B/page for C# (36.0% less), with paired p50 and p99 9.76% and 6.59% above C#. The [earlier interleaved short-page measurements](../page-stream/README.md) belong to `391d19e9`. The fixed revision reran the matrix and size sweep only.

## Method

The [client patch](profile.patch) changes only the fixture and measurements. It reuses the existing [adapter isolation and loader](../crossover/profile.patch). One serial Linux client in Docker on macOS runs .NET 10.0.13, Npgsql 10.0.3 and PostgreSQL 17.10. The two SDK revisions and hand-written reader share one physical connector with normal resets and auto-prepare. The SDK uses the compiled Task-based page reader, eight-row cap and 65,536-byte cumulative budget.

Cursor 1,023 returns one order. The ID is repeated ASCII x or repeated π with a trailing x for odd byte counts. The tenant takes five bytes and the number takes four. The largest ID exactly fills the remaining 65,527 bytes. The client checks UTF-8 width locally and via PostgreSQL octet_length before each case, then validates every result's length, ID, tenant and number after measurement. Repetitive payloads help isolate decoding and can compress well in storage. These data do not characterize arbitrary storage, concurrent requests or eight large rows per page.

Each sweep uses three fresh client and database trials. Each trial tests 16 cases in fixed size order. A case has three warmup rounds followed by 12 measured rounds. Reader order rotates by round. A block contains 128 calls with results retained until verification. Process-wide allocated-byte deltas bracket the calls. They include asynchronous continuations and any background allocation. Each sweep checks 221,184 timed pages and reports 36 paired blocks per case. Elapsed time is the mean per call within a block. No per-call tail inference is possible from this sweep.

## Reproduction

From the eval root, replay with Python 3.13. For fresh runs set `sdk` to a Cohesive clone containing the pinned commits and provide .NET 10 and Docker.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k text_size

work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --revision 17eb5c869e1b9d4e6b73db66691d80905e221ded --baseline "$probe/page-wire/native" --work "$work/matrix"
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study page-sizes \
    --baseline "$probe/page-stream/native" --work "$work/before"
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study page-sizes \
    --baseline "$work/matrix/results" --work "$work/after"
```

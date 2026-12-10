# Would cache reuse change the stopping point?

**Try 60,000 tokens of positive input growth plus output in the next rehearsal.** Keep the 45-minute deadline and report actual usage separately. This is an opt-in policy for authoring. No scores or previous dispatches changed.

Across [95 archived sessions](sessions.csv), replaying the same requests with every input token marked cached, then with none marked cached, left the new charge and first crossing unchanged at all 894 updates. This controls one source of variation. It does not standardize tool output, elapsed time or model behavior.

## Cutoffs observed before each trace ended

| Rule | Original 66 | Later 29 | Of the 14 later completions |
|---|---:|---:|---:|
| 100,000 gross | 66 | 29 | 14 |
| 60,000 uncached input + output | 0 | 15 | 0 |
| 40,000 positive growth + output | 0 | 7 | 1 |
| 50,000 positive growth + output | 0 | 3 | 0 |
| 60,000 positive growth + output | 0 | 0 | 0 |
| 15,000 output only | 0 | 1 | 0 |

These are observed crossings, not predicted completions. The original sessions were interrupted after four to six updates. The later group combines 3 partial-release, 6 fixed-SDK, 12 environment and 8 discovery runs. All 15 interrupted later sessions end before we can see how much work remains. The largest observed growth charge was 53,174. Rounding up to 60,000 preserves every observed prefix. Forty thousand cuts into one completed run. The three 50,000 crossings all involved semantic tools. An output-only cap leaves large tool responses uncharged.

## How the meter works

Count all model output once, including reasoning. Exclude the initial input, which includes the supplied task and tool definitions. On each subsequent request add the positive difference between its input and the preceding request's input plus output. For example, a first request with 10,000 input and 200 output followed by 11,000 input and 300 output costs 200 + 800 + 300 = 1,300 units. The same requests cost 1,300 under any valid cache labels.

Compaction can hide new content when the context shrinks. The meter gives no refund and counts later regrowth. It cannot identify replaced text within a same-size prompt. It rejects inconsistent per-request telemetry. Report gross input, cached input, output, elapsed time, first crossing and overshoot alongside this measure. It cannot enforce a monetary ceiling.

In [the guide comparison](../discovery-01/README.md), both MCP cancellation turns ended before editing. They reached 62,545 and 60,313 on the old trial meter. Their new charges were only 20,590 and 25,823. Neither observation establishes whether more time would yield a working implementation.

## Reproduce and run

From the repository root, audit the frozen reports and replay without model calls.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
python3.13 -m unittest discover -s "$d"
python3.13 "$d/budget_replay.py" --check
```

The separate `--check` command replays all 95 sessions and compares the CSV byte for byte. Pass an output path instead to inspect a fresh report.

Columns ending in k give the first one-based usage update reaching that threshold. Blank means unobserved. Trace paths are relative to [full-stack](../../../). Each checksum comes from the prior transcript inventory or pilot report.

For a new matched trial, follow the [prepared environment procedure](../environment-01/REPRODUCE.md) with `--growth-budget` in place of `--calibration-budget` for every arm. The flags are mutually exclusive. The original gross limit remains the default. Keep SDK, examples, tasks and tool inventory fixed within each comparison. Rehearse on fresh sessions before choosing a campaign limit.

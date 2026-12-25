# Cross-layer cancellation repair

[Issue #282](https://github.com/cohesivesystems/cohesive-evals/issues/282) · [Replay](../../cross_layer.py) · [Trial evidence](results.json) · [Previous mapping-only task](../atomic-repair-01/)

## The ambiguous symptom

After a 409 the order appears cancelled. A retry after restart reports 200.
Stock moved only in one incident. The HTTP statuses alone cannot identify the
write that committed. The task gives both symptoms and asks for a diagnosis
before editing, a production repair and an explanation of both retries.

The injected change wraps the second transition in TryTransition and returns
Conflict on a refusal. Returning a normal terminal value allows the preceding
order change to commit. The intended repair retains TryTransition on the
order, where the process must recognize Replay before writing inventory,
and propagates unhandled inventory refusal through the atomic boundary.

```diff
- var credit = await process.TryTransition(domain.InventoryTransitions.Release, reservation.Sku,
+ await process.Transition(domain.InventoryTransitions.Release, reservation.Sku,
      new StockQuantity(reservation.Remaining));
- if (credit.Outcome != StockOutcome.Released)
-     return RemainderOutcome.Conflict;
```

## Independent checks

The [faulty control](negative.json) and [clean control](positive.json)
use identical disposable instrumentation. Each incident begins from a fresh
restore of the same PostgreSQL checkpoint. The order has one shipped unit,
two outstanding, a shipping hold and one released unit. Order and stock
versions start at 4 and 0. A separate database connection reads both rows
after the first POST, after shutdown, after recovery, after retry and after
another replay.

| Incident | HTTP code on first request | Correct state after first request | After clearing fault, restarting and retrying |
|---|---|---|---|
| Inventory domain refusal | 409 OrderRemainderNotCancellable | Packed, two outstanding, stock 6, versions 4/0 | Cancelled, stock 9, versions 5/1 |
| Balance projection unavailable | 409 ReservationBalanceUnavailable | Cancelled, stock 9, versions 5/1 | Identical state, versions 5/1 |

For refusal, the evaluator adds a guard rejecting stock level 6 to the real
inventory release transition in a temporary build. It sets stock to 6 before
the first call and back to 7 while the host is stopped to remove the refusal.
That one-unit adjustment is fixture setup. A valid retry must add two units.
The broken implementation leaves the order cancelled and stock at 6 after
the refusal, then returns a successful balance with stock still at 7 after
the retry. For the projection fault the evaluator makes the balance reader
return its existing unavailable response after the read. It removes the fault
before restarting. Each second replay must report the same successful balance
without changing either version. The participant never sees the instrumentation.

## Results

Eight trials produced a complete repair and a correct explanation of both
failure paths. All eight restored the required release transition. Four
restored the exact reference. Four added a comment, and two of those also
advanced the process revision from 2 to 3. The five distinct source manifests
passed the five HTTP schedules, participant tests, refusal, projection fault,
restart and replay checks.

| Access | Passed | Used trace | Diagnosis (s) | C# texts | Total tokens | Charged | Output |
|---|---:|---:|---:|---:|---:|---:|---:|
| Source | 2/3 | N/A | 43.55 | 506 | 321,196 | 39,160 | 1,902 |
| Source + CLI | 3/3 | 2/3 | 36.99 | 322 | 383,892 | 25,101 | 2,102 |
| Source + MCP | 3/3 | 3/3 | 43.94 | 377 | 396,280 | 28,870 | 1,928 |

Token columns are medians over all attempts, including the capped turn.
Diagnosis and C# exposure are medians over available pre-edit markers.
The second source-only reader reached 41,324 charged tokens at the first
usage update above 40,000 while exploring package documentation. It made
no application change and supplied no diagnosis. It counts as incomplete.

All five successful trace calls occurred before diagnosis and identified
the exact broken snapshot. The third CLI session also requested trace help.
The CLI session without a trace opened the raw export directly. On the earlier
HTTP mapping defect, zero of six tool-enabled agents called the trace.
The new task involves both the process and its host mapping. The problem
statement and defect changed together, so the difference is descriptive.

The source-only arm used the fewest gross tokens and the most charged tokens
at the median. Across three attempts per arm the total charged usage was
109,203 for source, 75,033 for CLI and 90,031 for MCP. The reader that hit
the cap and variation in cached prefixes both matter to this comparison.

## Design and limitations

The source, CLI and MCP configurations reuse the [previous runner](../../atomic_repair.py),
three rotating blocks, 300 seconds and 40,000 uncached input plus output tokens
per session. The pre-edit workspace is regenerated from the broken application.
The inspector checks the exact Service-to-Process reference. Both fingerprints
change. The SDK in the application stays at 689adb2b. Discovery tools stay at
179d1e17. The CLI condition can also open JSON directly. The MCP sidecar serves
the same export on a read-only mount. Tool use is optional. Claude is excluded.

The SDK CLI needs an explicit application lockfile path for package lookup.
The MCP export does not include package inputs, so MCP signature lookup can
fail even while route tracing works. [#285](https://github.com/cohesivesystems/cohesive-evals/issues/285)
tracks aligning these inputs. Results describe the complete configurations as
run. They cannot isolate the effect of the trace command, cache state or
concurrent grading. Three trials on one defect give little statistical power.

Time to diagnosis is measured from the submitted message to completion of the
first successful DIAGNOSIS print command. The grader retains the diagnosis,
tool sequence, final explanation and patch for review. C# exposure counts
distinct trimmed source and test line texts containing a word character seen
in shell output before that marker. This proxy omits repeated lines, prose,
JSON, MCP payloads and truncated output. It cannot establish comprehension.
Gross tokens include cached input on each request. Charged tokens include
uncached input and output. Elapsed turn time excludes startup and grading.

Each distinct production submission runs the existing five HTTP schedules
and participant tests before the two fault scenarios. Only identical clean
manifests share a grade. The initial live comparison treated HTTP tuples and
saved JSON lists as different types. The runner normalizes those pairs and
rescores the recorded observations, with regression tests covering both forms.

## Replay

Use the private [atomic-04](../../../order-fulfillment/campaigns/atomic-04/)
reference, [reader tools](../atomic-reader-01/), and the matching Linux exec
server. Run from the evaluation root with Docker, .NET 10 and Python 3.13.
Use a new output directory for each panel.

```sh
export PYTHONPATH="$PWD"
out=.benchmark-runs/cross-layer-replay
runner=benchmarks/sdk-discovery/cross_layer.py
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS"
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --binary "$EXEC_SERVER"
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --qualify
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --collect
```

Verify the controls and review the recorded explanations separately from
the mechanical pass criteria. Unexpected source layouts stop fault injection.
A setup error or controller limit is separate from an incorrect repair.

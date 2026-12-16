# Matched cancellation repairs with package discovery

[Package parity #285](https://github.com/cohesivesystems/cohesive-evals/issues/285) · [Panel #286](https://github.com/cohesivesystems/cohesive-evals/issues/286) · [Trial table](trials.csv) · [Evidence](results.json) · [Runner](../../repair_panel.py)

## Results

All 44 submitted repairs passed. The remaining source-only session identified
the refusal defect, then spent its remaining budget inspecting compiled SDK
code. It stopped at 40,365 charged tokens with no source change. That attempt
counts against completion and has no behavioral grade. The 44 submissions
produced seven distinct application manifests. All 45 sessions printed a
diagnosis before editing or stopping.

| Available tools | Passed | Gross tokens | Charged tokens | Charged sum | Seconds to diagnosis | C# lines exposed |
|---|---:|---:|---:|---:|---:|---:|
| Source only | 14/15 | 171,187 | 20,825 | 303,375 | 13.9 | 362 |
| Source + CLI | 15/15 | 196,630 | 23,169 | 308,891 | 15.0 | 302 |
| Source + MCP | 15/15 | 201,743 | 22,898 | 322,312 | 21.3 | 361 |

The table uses per-session medians except for pass counts and charged sums.
The pooled medians hide different effects by defect.

| Median charged tokens | Source only | Source + CLI | Source + MCP | Successful trace and signature lookup among enabled trials |
|---|---:|---:|---:|---:|
| Mapping | 11,564 | 11,879 | 11,875 | 0/10 |
| Replay | 16,428 | 23,441 | 22,898 | 0/10 |
| Refusal | 31,655 | 27,066 | 28,797 | 10/10 |

The refusal repair required an SDK decision. A normal return commits staged
writes. A strict transition propagates refusal so both writes roll back.
CLI and MCP sessions used 14.5% and 9.0% fewer median charged tokens here
than source alone. The advantage disappears across the panel. In replay,
charged usage increased even without recorded trace or signature calls.
The comparison estimates the effect of offering each interface. Individual
tool calls cannot explain the spread.

Three MCP sessions searched for `Abort` and received no hits. A fourth tried
`AbortAtomic` with the same result. All five found `ProcessContext.Transition`.
The next focused comparison should index a short runnable rollback example
under those terms and `TryTransition`, holding package inputs fixed. Measure
time to the correct signature and tokens spent after diagnosis on refusal.

## Three defects

Each author gets a fresh offline copy of the [qualified cancellation reference](../../../order-fulfillment/campaigns/atomic-04/).
The mapping and replay prompts are identical. Both applications return 409
instead of 200 at the first retry. A symptom alone cannot locate the defect.

| Fault | Mutation | Independent failure signal |
|---|---|---|
| [Mapping](../atomic-repair-01/) | Swap Replay and Conflict in the HTTP declaration. | Cancel-first retry returns 409. |
| Replay | Return early only for Conflict. Replay falls through to a second release with zero remaining units. | Cancel-first retry returns 409. |
| [Refusal](../cross-layer-01/) | Return a normal Conflict after catching inventory refusal. | The order commits alone. Replay returns 200 without repairing the lost credit. |

The refusal task includes the contrasting case of an unavailable projection
after a successful commit. For that case a retry must leave both versions unchanged.
Every distinct completed application manifest receives the same checks across
all three tasks. Grading runs cancellation-first, shipment-first, three races,
the participant tests, and two fault injections with independent SQL snapshots,
restart, retry and repeat. A failed check can stop later tests. The evidence
stores outcomes once per complete manifest hash. Identical repairs share a grade.

## Discovery parity

The evaluation wrapper copies the nested application lock to the CLI working
directory and passes that same lock and local Cohesive packages to the workspace
exporter. MCP and CLI receive the two frozen documents generated from the
faulty application before editing. Author workspaces contain application SDK
689adb2b. The optional discovery tools remain pinned to 179d1e17. No change to
the global SDK or the existing controls is required.

Before dispatch the runner compares the complete CLI result with MCP structured
content for trace-post and three lookups. Every snapshot has identical results
across transports. The two tools indexed 20 packages. They returned four
ProcessContext.Transition overloads, two ProcessContext.TryTransition overloads
and two MapAtomicPost overloads. The application snapshot is deliberately static.
The CLI exposes the JSON files directly, while MCP serves them through a sidecar.
This design tests equivalent package and semantic inputs. Navigation differs.

## Design and measurement

- The seeded schedule groups the three arms by defect and repeat and shuffles
  the 15 trios. The three sessions in a trio run concurrently. Grading can
  overlap with author sessions. Each author uses gpt-6.2-sol at default effort,
  with a 300-second deadline and 40,000 uncached input plus output tokens.
  Capped turns count toward attempts and cost. Model usage is reported after
  requests, so the final update can exceed the limit.
- Each prompt names the available interface. Tool use is optional. A trace
  counts when the returned snapshot matches. A lookup hit requires returned
  signature evidence. Calls to help alone, direct JSON reads and mere access
  to a tool do not establish a successful trace. Combined or truncated shell
  output may hide evidence.
- Gross tokens include all cached input across requests. Charged tokens subtract
  cached input. Cache state, common prompt prefixes and concurrent execution
  complicate timing and usage comparisons, including comparisons with older
  serial panels. The observed arms differ in access. Readers chose how to use it.
- Diagnosis time starts at the submitted task and ends at a successful
  DIAGNOSIS print before the first recorded file change. C# exposure counts
  distinct trimmed source and test line texts containing a word character
  visible in shell output by that point. Repeated lines count once. JSON,
  MCP results and omitted output are excluded. Exposure is a proxy for reading.
- Each task targets the same cancellation operation. Five attempts per cell
  support descriptive comparisons within this panel. Generalization across
  models, applications or SDK revisions requires additional evidence.

## Replay

Use the private [atomic-04 replay](../../../order-fulfillment/campaigns/atomic-04/#replay)
for PAIRED. INPUTS points at the [published reader tools](../atomic-reader-01/#replay).
EXEC_SERVER must be the matching Linux Codex executable. Run from the repository
root with Docker, Python 3.13, .NET 10 and an authenticated Codex controller.
Choose a fresh output directory.

```sh
export PYTHONPATH="$PWD"
out=.benchmark-runs/repair-panel-replay
runner=benchmarks/sdk-discovery/repair_panel.py
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS"
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --binary "$EXEC_SERVER"
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --qualify
python3.13 "$runner" "$out" "$PAIRED" "$INPUTS" --collect
```

The first invocation prepares and verifies all three failures, packages and traces
without a model call. The second launches paid sessions. To overlap grading as
in this panel, start --follow in another terminal during authoring in place of
--qualify. Wait for both processes to finish before collection.

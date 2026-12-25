# Randomized comparison of atomic SDK summaries

[SDK #951](https://github.com/cohesivesystems/cohesive/issues/951) · [Evaluation #293](https://github.com/cohesivesystems/cohesive-evals/issues/293) · [Member changes](summaries.json) · [Trial table](trials.csv) · [Matched differences](paired.json) · [Runner](../../summary_panel.py)

## Findings

The enhanced summaries used fewer charged tokens in 21 of 45 matched
pairs. The median paired change was **+66 tokens**. The total fell 1.3%
from 767,819 to 757,611. Source-only attempts account for the entire net
decrease. Combined CLI and MCP usage rose by 8,014 tokens (1.7%).

| Interface | Passed | Median charged | Median gross | Diagnosis (s) | Distinct C# lines |
|---|---:|---:|---:|---:|---:|
| Source | 13/15 → 14/15 | 12,113 → 13,800 | 185,684 → 185,511 | 14.8 → 16.6 | 317 → 373 |
| CLI | 15/15 → 15/15 | 13,673 → 13,471 | 192,203 → 206,849 | 15.5 → 19.0 | 360 → 353 |
| MCP | 15/15 → 15/15 | 14,035 → 14,260 | 203,934 → 183,617 | 17.3 → 17.0 | 347 → 340 |

Arrows compare current with enhanced. All 90 readers recorded a diagnosis
before editing or stopping. All 87 completed repairs passed across 11 distinct
application manifests. All three budget stops were source-only refusal
sessions. Both capped control edits passed separate checks. In the enhanced
arm a reader used `return process.Fail(RemainderOutcome.Conflict)` after
a handled refusal. This rolled back both rows and returned HTTP 500 instead
of 409. The reader saw none of the targeted summaries. See
[SDK #954](https://github.com/cohesivesystems/cohesive/issues/954).

### Which defects exercised discovery?

| Defect | Passed | Median charged | Readers shown a targeted member |
|---|---:|---:|---:|
| HTTP mapping | 15/15 → 15/15 | 10,468 → 11,863 | 0/15 → 0/15 |
| Replay | 15/15 → 15/15 | 13,340 → 12,734 | 1/15 → 0/15 |
| Transactional refusal | 13/15 → 14/15 | 25,561 → 23,136 | 12/15 → 8/15 |

Exposure includes any of the 11 targeted members in the assigned version.
Mapping and replay provide little information about the revised wording.
In refusal, all 20 CLI and MCP sessions saw the shared MapAtomicPost
summary before diagnosis and received the rollback example. None attempted
method-body inspection after diagnosis. The source-only group recorded
three such attempts per version.

On refusal, CLI median charged usage rose from 18,682 to 22,033 and MCP
fell from 24,757 to 23,136. Each interface passed all five in each version.
Only one enhanced reader saw Process.Atomic. None saw PrepareAtomic.
The enhanced cardinality mismatch flag appeared twice and the enhanced
ExactlyOne summaries were never displayed. A useful next task would
require binding a new atomic command to a singleton query and distinguishing
zero, duplicate and unauthorized results. This would test discovery of the
remaining APIs directly.

## What readers could see

The [control](current.json) uses the [clarified HTTP summary](../http-summary-01/)
and [rollback example](../rollback-01/). The [enhanced version](enhanced.json)
adds [11 XML summary changes](https://github.com/cohesivesystems/cohesive/commit/ebc9922b)
from four packages. Topics include process declaration, four strict transition
overloads, two handled transition overloads, PostgreSQL command preparation,
two exact-one query APIs and the cardinality mismatch flag. The revised typed transition summary gives this guidance.

> Apply the typed transition and bind its outcome. In an atomic process, rejection stops execution and rolls back prior writes. Check IsTransitionRejected before RequireResult(). Use TryTransition when a non-writing rejection should return an outcome.

Both treatments use identical 689adb2b application binaries, 179d1e17 tool
launchers and the same b77c7b00 discovery assembly. The private test feed
retains package versions and changes only reviewed XML text and derived
NuGet lock hashes. Do not publish these private copies. The SDK build
emitted all 11 summaries. The preflight checks both transports against the
frozen service and process documents for each defect. The trace, guidance,
signatures and lookup results must match across versions after substituting
the reviewed summaries. The three source trees are checked against the
[original fault fixtures](../repair-panel-01/) before changing documentation.

## Design and grading

The [schedule](schedule.json) shuffles 15 defect and repeat blocks with
seed 293. Each block launches six independent sessions concurrently in
randomized order. A pair shares a defect, interface and repeat index.
The model does not receive the documentation version label. Each session
uses gpt-6.2-sol with default effort, the same Linux exec-server, 300 seconds
and a limit of 40,000 uncached input plus output tokens. Usage notifications
can cross the limit by one request. PostgreSQL grading overlaps authoring.

Mapping and replay have identical prompts and the same first retry symptom.
One swaps Conflict and Replay in the response declaration. The other lets
a replay reach another inventory release. Refusal requires distinguishing
an inventory refusal before commit from an unavailable read after commit.
All completed repairs run participant tests, two operation orders, three
races and both injected faults with restart, SQL state and replay checks.
Grading is shared only for identical application digests within a version.
Capped sessions count in costs and attempts. Separate saved-work diagnostics
never change official scores.

## Reading the evidence

The CSV includes per-trial gross tokens, charged tokens, diagnosis latency,
C# exposure and method-body inspection attempts. See the
[measurement definitions](../http-summary-01/#measurements). Each JSON
report lists the exact members first visible in fresh MCP lookup items,
related hits or normalized command output. Counts require the complete
summary. A displayed member can be incidental. Exposure is distinct from
comprehension. Direct package reads can expose documentation in source-only
sessions. Comparisons include every assigned reader independently of use.

The paired report subtracts current from enhanced within each matched block
and interface. Negative differences mean fewer charged tokens. Medians of
paired differences can differ from differences of marginal medians. Cache
reuse and parallel work affect timing and usage. Five repeats per cell on
one model and one endpoint limit generalization. The three defects do not
exercise every revised API equally.

## Replay

Use the [prior paired application and tool inputs](../http-summary-01/#replay).
Retain the exact verified rollback discovery assembly, authenticated controller
and matching Linux exec-server. Choose a fresh output directory.

```sh
export PYTHONPATH="$PWD"
out=.benchmark-runs/summary-replay
runner=benchmarks/sdk-discovery/summary_panel.py
python3.13 "$runner" "$out" "$PAIRED" "$tools"
python3.13 "$runner" "$out" "$PAIRED" "$tools" --binary "$EXEC_SERVER"
python3.13 "$runner" "$out" "$PAIRED" "$tools" --qualify
python3.13 "$runner" "$out" "$PAIRED" "$tools" --inspect-capped
python3.13 "$runner" "$out" "$PAIRED" "$tools" --collect
```

Only the binary invocation launches paid sessions. To overlap grading, use
`--follow` during authoring in another terminal in place of `--qualify`.
Wait for both processes before diagnostic checks and collection. Reports
are written under current/ and enhanced/ as results.json.

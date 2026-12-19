# Stage 19 with native temporal relationships

**The clearest difference was the size of the change.** All eight GPT
Cohesive submissions changed 6–7 lines in three regions. Conventional C#
submissions changed 47–51 lines in 6–11 regions. Cohesive used fewer charged
tokens in six of eight pairs. The aggregate saving came during review.

| Across eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Charged tokens for the first draft | 139,356 | 143,038 |
| Charged tokens during review | 91,977 | 58,599 |
| Total charged tokens | 231,333 | 201,637 |
| Median per session | 26,019 | 24,017.5 |
| Added plus deleted application lines | 393 | 51 |
| Changed regions | 70 | 24 |
| Median added, edited or dropped members | 5.5 | 2 |
| Median final application SLOC | 508.5 | 126 |

Charged tokens count uncached input plus output. Changes compare final
Search.cs against each author's own starter. A signature replacement
counts as a removal and an addition. Application measures exclude SDK code,
supplied contracts and temporary probes. All sessions finished within
60,000 charged tokens and 45 minutes. There were no replacements.

## How the change was expressed

All eight Cohesive authors registered DispatchName, declared the AsOf
relationship and placed its value first in the fallback chain. The [first
Cohesive submission](results/Cohesive-1-1-final.cs) illustrates the three
edits. The [matched conventional submission](results/Conventional-1-1-final.cs)
also implements the SQL that selects the winner and identifies the owners
of both correction intervals.

The original stage 18 starters still had explicit correlations. All eight
Cohesive authors retained them and none introduced Include. The new
temporal lookup infers correlation, but this task provides no evidence
about voluntary migration of old joins or adoption of reusable fragments.
The [reviewed native reference](../Cohesive.cs) was hidden.

## Matched results

The [protocol](protocol.md) paired one build-only review and one executable
offline review per starter and stack. Both used independent first drafts.
Exercise required running offline checks after the draft was sealed.

| Starter | Review | C# tokens | Cohesive tokens | C# changed lines | Cohesive changed lines |
|---|---|---:|---:|---:|---:|
| 1 | exercise | 26,248 | 28,781 | 51 | 7 |
| 1 | build | 25,790 | 19,864 | 51 | 6 |
| 2 | exercise | 39,264 | 26,267 | 49 | 6 |
| 2 | build | 23,474 | 20,515 | 50 | 6 |
| 3 | build | 25,331 | 21,768 | 47 | 6 |
| 3 | exercise | 28,473 | 33,675 | 51 | 6 |
| 4 | build | 24,594 | 20,947 | 47 | 7 |
| 4 | exercise | 38,159 | 29,820 | 47 | 7 |

Cohesive used 2.6% more tokens drafting and 36.3% fewer in review, for a
12.8% total reduction. It used fewer tokens in all four build-only pairs
and two of four exercise pairs. Every exercise author ran a successful
dotnet run command. All four Cohesive exercise authors used PreviewAsync
and AffectedRoots. One corrected a temporary probe expectation after
two unsuccessful invocations. The submitted application stayed unchanged
in every Cohesive review. Three conventional exercise reviews changed
application code. Two made the Keys, Read and Names methods virtual.
A review edit alone does not establish a defect or repair.

## Correctness and measurement limits

All 16 Cohesive checkpoints passed the original 65 checks and cold
reopen. The original SQL observer blocked all 16 conventional checkpoints
because it did not recognize paired text and bigint arrays in reverse
queries. The [frozen grades](results/results.json) retain those outcomes
as unsupported. The [separate diagnostic](replay.json) uses the same
[observer extension](../../replay_time.py) as the baseline.

All 11 distinct conventional sources passed the diagnostic checks and
cold reopen, covering all 16 blocked checkpoints. We observed no escaped
defect. The frozen grades cannot establish a comparative escape rate.

In the [earlier cohort](../../README.md), Cohesive used 57% more tokens
and changed 885 lines versus 397. In this rerun Cohesive usage fell 32.9%
and conventional usage rose 20.8% even though conventional packets were
unchanged. Both contributed to the reversal. With four starter pairs,
repeated authors and a combined SDK and guide intervention, these results
describe this requirement. They cannot establish a general token advantage
or isolate the guide's effect. The narrower change scope held in every
pair, with 87% fewer changed lines overall.

## Verification

Use the [native qualification environment](../README.md#reproduction)
and add the temporal and native directories to PYTHONPATH. Run from this
directory. PREVIOUS is the sealed baseline stage 19 run. RUN is the
qualified native directory containing controls and faults. The archived
[manifest](manifest.json) pins the inputs. Run check_native.py offline
to check the published evidence. For a fresh authorized run, prepare
and validate before dispatch. Each live invocation dispatches 16 sessions
and requires a fresh run directory after qualification.

```sh
python3.13 check_native.py
set -- "$MATCHED" "$NATIVE_FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 native_study.py prepare "$@"
python3.13 native_study.py validate "$@"
python3.13 native_study.py live "$@"
python3.13 native_study.py grade "$@"
python3.13 native_study.py export "$@"
python3.13 replay_native.py "$@"
```

Build the existing quality profiler before export. Local execution graded
sealed pairs as they finished, using the same grade_pair helper. Only
application files and structured evidence are archived from the sessions.

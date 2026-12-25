# A runnable test fixture reduced partial-release effort

[Design and replay instructions](README.md) · [Validated measurements for all 24 sessions](results.json)

Use the runnable fixture by default for the next compact starter. Keep the
application map optional. Address the transaction setup problem before running
another cancellation cohort.

## Results

All 24 slots ran with a combined charge of 1,247,546 tokens. Independent
evaluators passed 23 submissions and participant test commands passed 19.
Each row below covers three fresh sessions. Tokens and net nonblank lines
are means rounded to the nearest unit. Budget stops include any final event
overshoot. The harness evaluated the saved work even when the controller stopped.

| Task | Starter | Evaluator | Tests | Budget stops | Charged | Gross | Production Δ | Test Δ |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Partial release | Baseline | 3/3 | 3/3 | 0 | 48,959 | 635,129 | +36 | +271 |
| | Map | 3/3 | 3/3 | 0 | 48,939 | 590,863 | +37 | +241 |
| | Fixture | 3/3 | 3/3 | 0 | 40,790 | 493,246 | +33 | +140 |
| | Both | 3/3 | 3/3 | 0 | 40,491 | 593,110 | +38 | +129 |
| Cancellation | Baseline | 2/3 | 0/3 | 3 | 60,899 | 751,783 | +91 | +171 |
| | Map | 3/3 | 2/3 | 3 | 61,761 | 1,348,889 | +110 | +358 |
| | Fixture | 3/3 | 2/3 | 2 | 58,472 | 992,817 | +101 | +234 |
| | Both | 3/3 | 3/3 | 2 | 55,537 | 927,041 | +102 | +205 |

## Comparing one factor at a time

Each comparison pools six attempts on each side, balancing the other factor.
All budget stops and test failures stay in the denominator.

| Task | Factor | Mean charge off → on | Change | Participant tests off → on |
|---|---|---:|---:|---:|
| Partial release | Fixture | 48,949 → 40,641 | −17.0% | 6/6 → 6/6 |
| Partial release | Map | 44,875 → 44,715 | −0.4% | 6/6 → 6/6 |
| Cancellation | Fixture | 61,330 → 57,005 | −7.1% | 2/6 → 5/6 |
| Cancellation | Map | 59,686 → 58,649 | −1.7% | 2/6 → 5/6 |

On partial release the fixture saved an average of 6,868 uncached input
and 1,441 output tokens. The saving was similar with the map (8,448) and
without it (8,169). It used fewer tokens in four of six matched pairs.
Together the two changes cost 17.3% less than baseline.

The fixture shifted work into the starter. Mean new test LOC fell from
255.8 to 134.5, and the final test trees averaged 258.8 and 258.5 lines.
All six fixture authors reused ApplicationProcess for partial release.
Explicit verification package searches fell from 26 to 3 on partial release
and from 23 to 2 on cancellation. This proxy counts shell commands mentioning
Assurance or Simulation together with unzip or packages/ before a heredoc.
It misses generic package exploration and is separate from the token meter.
This experiment bundles the host, offline example and locked references.
It cannot identify which part of the fixture mattered most.

Ten cancellation sessions hit the threshold. The two completed sessions
were both in repeat 2. The combined cell cost 8.8% less than baseline, but
its lowest charge (45,785) came from the only direct SQL implementation.
The other two combined attempts hit the limit. Observed charges understate
the effort needed to finish. The map and fixture each coincided with better
test outcomes, with only three observations per cell.

## Failure review

All 11 authors who used PrepareTransition encountered the registration
attachment error in startup output. The other author used Npgsql for
cancellation. Prioritize [#879](https://github.com/cohesivesystems/cohesive/issues/879)
and include named partition and ID arguments in the runnable example.

| Cancellation slot | Participant test finding |
|---|---|
| Baseline 1 | Left the placeholder runner unchanged |
| Baseline 2 | Expected success but received HTTP 409, also caught independently |
| Baseline 3 | Referenced a missing AppProcess helper |
| Map 3 | Read Kind directly from OfflineTransitionResult, CS1061 |
| Fixture 1 | Could not infer Select type arguments, CS0411 |

Baseline 2 passed ID before partition in both local ApplyAsync calls. Both
are strings. We replayed the frozen patch in a disposable tree, swapping
only the two argument pairs. The five independent scenarios and participant
tests then passed. Its original behavioral failure stands.

All 23 submissions that changed tests included new task-specific checks.
The 19 passing test commands therefore all included work beyond the starter.
This is a source review and does not establish equal coverage or assertion
quality. The fixture makes [offline verification](https://github.com/cohesivesystems/cohesive/issues/880)
easier to find while leaving the transaction setup problem intact.

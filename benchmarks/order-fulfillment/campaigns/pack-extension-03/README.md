# Guarded fields in pack extension

[Evaluation #303](https://github.com/cohesivesystems/cohesive-evals/issues/303) · [SDK PR #967](https://github.com/cohesivesystems/cohesive/pull/967) · [Trials](trials.csv) · [Discovery audit](discovery.csv) · [Replay](../../tasks/pack-extension/README.md)

Five fresh submissions passed all 38 application observations, up from three in the [Match cohort](../pack-extension-02/README.md). Every author reached the token limit in both cohorts. No session finished the complete assignment, which also required new tests and a submission document.

| Metric | Match at 0c4efa50 | Guarded fields at 7f516b1b |
|---|---:|---:|
| Independent passes | 3/5 | 5/5 |
| Passing added regression tests | 3/5 | 2/5 |
| Sessions with presence errors during development | 5/5 | 2/5 |
| Median charged | 60,782 | 62,595 |
| Median uncached input | 55,075 | 54,648 |
| Median output | 7,427 | 8,446 |
| Median gross | 1,196,440 | 1,222,799 |
| Median production LOC change | +123 | +148 |
| Median test LOC change | +152 | +185 |
| Median author seconds | 214 | 231 |

The five new sessions used the same gpt-6.2-sol controller, packet, starter code, runtime image, inherited database, CLI wrapper and 60,000 uncached-input-plus-output limit. The [SDK packages](dependency-manifest.json), locks and CLI example changed. See [frozen plan](freeze.json) and [source fingerprints](cohesive-inputs.json). Slots ran concurrently with isolated databases. The grader replayed saved patches and usage events. Gross includes cached input. The meter can overshoot at its last update. All medians include capped work. LOC counts net nonblank lines including comments. This small historical comparison cannot isolate the compiler effect or measure cost to completion.

## Failure review

All five used ProcessQuery.Match. Repeats 2, 4 and 5 used direct projections without RequireValue. Repeat 1 passed the inherited tests only. Repeats 3 and 4 added passing tests. Repeats 2 and 5 independently wrote `before.SequenceEqual(await Snapshot(...))`. Their test projects failed with CS4007 because a ReadOnlySpan would survive an await. Awaiting the snapshot into a local before comparing avoids this pattern. Application behavior and test execution are separate grades.

Repeats 1 and 3 hit presence errors after assigning a field to a local variable. Both worked around this with explicit assertions. In disposable copies of their saved work, removing RequireValue on Row.Quantity and Entity.Remaining reproduced migration and startup failures respectively. Replacing only the analyzer with the follow-up [bb813398](https://github.com/cohesivesystems/cohesive/commit/bb813398) made both modified applications pass all 38 observations. This separate diagnostic replay involved no new authors and does not change the scores. The follow-up has no fresh five-trial cohort.

## Discovery cost

| Across five sessions | Match | Guarded |
|---|---:|---:|
| Uncached input | 271,529 | 269,376 |
| After CLI-classified commands | 97,486 | 89,388 |
| After mixed commands including CLI | 84,084 | 84,076 |
| After other commands | 67,615 | 62,273 |
| No associated tool action | 22,344 | 33,639 |
| Output bytes from commands including CLI / all bytes | 602,269 / 1,079,095 | 524,688 / 1,159,213 |
| Complete lookup pages with zero matches | 73 / 270 | 97 / 332 |
| Repeated signature occurrences | 56 / 950 | 80 / 1,104 |

[Audit code](../../tasks/pack-extension/discovery_cost.py) groups completed actions at the next controller usage update. The category heuristic uses visible shell commands and separates recognized mixed activity. Each interval includes other context, so these associations are not exact token charges per tool. Byte counts include the whole shell output, including combined commands. The audit counts only complete JSON lookup lines. Hits include related items. Repeats use package, namespace and signature within a session. Presence errors count command outputs with the matching diagnostic text.

The largest opportunity appears to be narrowing the initial search. API execution and processes accounted for 523 of 950 baseline signature occurrences and 590 of 1,104 new ones. Exact repeats were uncommon. Try a compact lookup that shows one working path from process definition to PostgreSQL binding and HTTP response, with optional expansion for other overloads. Compare against this freeze before changing the default.

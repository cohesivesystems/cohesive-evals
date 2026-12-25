# Pack extension with bounded query cardinality

[Evaluation #299](https://github.com/cohesivesystems/cohesive-evals/issues/299) · [SDK PR #962](https://github.com/cohesivesystems/cohesive/pull/962) · [Trial CSV](trials.csv) · [Historical comparison](../pack-extension-01/README.md) · [Runner and replay instructions](../../tasks/pack-extension/README.md)

Three of five new submissions passed all 38 independent observations and added passing regression tests. All five used ProcessQuery.Match and reached the token limit. No session finished the whole assignment including SUBMISSION.md.

| Measure | Frozen Cohesive | With Match |
|---|---:|---:|
| Independent passes | 2/5 | 3/5 |
| Added passing tests | 1/5 | 3/5 |
| Controller completed | 0/5 | 0/5 |
| Median charged | 60,764 | 60,782 |
| Median uncached input | 56,094 | 55,075 |
| Median output | 5,542 | 7,427 |
| Median gross | 984,526 | 1,196,440 |
| Median production LOC change | +141 | +123 |
| Median test LOC change | 0 | +152 |
| Median author seconds | 179 | 214 |

Medians include all five attempts and are computed independently. LOC counts net nonblank source lines including comments. The meter stops at the next usage update after 60,000 uncached input plus output tokens. Gross includes cached input. All ten sessions were censored by the cap. The results show how much work survived the budget. They cannot estimate the tokens needed to finish.

## Review of reconstructed submissions

| Repeat | Independent result | Participant tests |
|---|---|---|
| 1 | Migration failed during initialization. Binding the atomic service would bypass configured receipts, history or outbox storage. | Inherited tests failed on startup. |
| 2 | 38/38 | Passed, +217 test lines |
| 3 | 38/38 | Passed, +188 test lines |
| 4 | 38/38 | Passed, +152 test lines |
| 5 | First assertion failed. Missing role returned HTTP 403 with an empty body. The required body was `{"code":"Forbidden"}`. Later assertions were unobserved. | Only inherited tests passed. |

All five patches used Process.Atomic and checked IsAmbiguous before testing Row for absence. The PostgreSQL probe bounds the number of rows to two. Four submissions still used long.MaxValue for maximumBytes. Only repeat 1 chose a practical byte limit. Repeat 5 used MapAtomicPost with a grant callback and left its denial response at the default.

In command output, REL2255 appeared in four historical sessions and none here. No new session encountered REL2258 either. All five saw validation diagnostics for possibly absent order fields, and repeats 2, 3 and 4 also saw them on match projections. These were intermediate diagnostics. [Cohesive #964](https://github.com/cohesivesystems/cohesive/issues/964) tracks preserving presence across early null returns.

## Comparison limits and provenance

The comparison uses the five archived Cohesive sessions from aaad5f6d and five fresh concurrent authors. No other arm was rerun. The original campaign mixed stacks in four-session blocks, so timing and cache conditions can differ. This is a small historical comparison with a bundled SDK and CLI change. It does not establish causality.

The [freeze](freeze.json) references the original schedule and task by hash. All author dispatch fields except the versioned source manifest matched the historical slots. Application and test code, database bytes, author image, controller, model, budget, CLI wrapper and task text were fixed. Package versions, offline locks and CLI contents changed. The rebuilt [28 packages](dependency-manifest.json) and [starter manifest](cohesive-inputs.json) pin the private SDK build from 0c4efa50. The packaged CLI returned the tested Match example. The original transaction control passed all 38 observations on the new starter before dispatch.

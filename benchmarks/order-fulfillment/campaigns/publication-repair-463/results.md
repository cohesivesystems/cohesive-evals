# Warehouse verification and repair reserve (#463)

**Seven of ten participant suites passed at handoff and seven passed final replay.** One failed draft recovered and one passing draft regressed. All ten independent application grades passed. The [#460 cohort](../publication-verify-460/results.md) also finished at 7/10 participant passes. Both fresh arms used the reserve, so this historical comparison cannot isolate its causal effect.

| Metric | Standard | Ranked navigation |
|---|---:|---:|
| Official application pass | 5/5 | 5/5 |
| Clean suite pass at handoff | 3/5 | 4/5 |
| Failed draft recovered | 1/2 | 0/1 |
| Passing draft regressed | 1/3 | 0/4 |
| Clean final suite pass | 3/5 | 4/5 |
| Successful author-issued test during repair | 1/5 | 1/5 |
| Median remaining allowance | 7,612 | 7,253 |
| Median charged tokens during repair | 8,860 | 8,146 |
| Median total charged tokens | 41,024 | 41,928 |
| Median gross tokens including cache | 572,195 | 566,384 |
| Median elapsed seconds including verification | 165.2 | 144.5 |
| Median net production / test LOC | 31 / 154 | 31 / 138 |
| Median official database reads | 13,694 | 13,702 |

## What consumed the reserve

Each session used two turns on one thread, with no reset of the 45 minute deadline or token ledger. Each paused on the first usage update reaching 32,000 charged tokens. Clean verification took a median 13.9 seconds. The actual repair allowance ranged from 3,449 to 7,836 tokens, with a median of 7,299. Every session crossed 40,000 on the final usage update. Observed charges were 40,164–45,070, including the last request. This is a notification-based threshold with overshoot.

All ten authors opened repair with a shell command inspecting files or the workspace. Its median output was 17,833 bytes, including mixed commands. The median repair turn had two model requests. Seven authors changed test files and none changed production files after handoff. Only two completed a successful publication-test command during repair, both on previously passing drafts. An interrupted command may have changed files without returning a result.

| Repeat | Standard draft → final | Ranked draft → final | Remaining standard / ranked |
|---|---|---|---:|
| 1 | Invalid scan report → build failure | Pass → pass | 7,545 / 6,572 |
| 2 | Pass → pass | Pass → pass | 7,836 / 7,266 |
| 3 | Pass → build failure | Pass → pass | 7,801 / 3,449 |
| 4 | Invalid scan report → pass | Invalid scan report → build failure | 7,079 / 7,332 |
| 5 | Pass → pass | Pass → pass | 7,612 / 7,253 |

All three unsuccessful drafts lacked a valid scan report. In repeat 4 both had the unchanged smoke-test template, so the authors still needed to implement much of the suite. Standard succeeded. Ranked failed compilation on a nullable database name. In repeat 1 the standard author expanded an eight-line probe to 262 lines. Correcting a malformed string in a disposable copy exposed an invalid third-field access on a two-element tuple. The repeat 3 standard regression was a damaged interpolated URL in a test. No diagnostic copy affected grades.

## First pass and source inspection

| Metric | Standard | Ranked |
|---|---:|---:|
| Observed author-issued pass | 3/5 | 4/5 |
| Median seconds to first observed pass | 109.5 | 119.1 |
| Median surrounding token readings | 29,461 / 29,604 | 31,100 / 31,264 |
| Mean complete starter file bytes | 18,056 | 14,592 |
| Mean tokens in whole-file batches | 7,349 | 6,611 |
| Mean broad inspection tokens | 10,530 | 8,390 |
| Mean SDK discovery tokens | 5,445 | 10,525 |

Timing measures recorded command completion from the first user item. The token readings bracket completion and can span an interruption. The independent draft check and final replay do not count as author-issued passes. All five initial indexed CLI searches returned matches. Exact starter file hits exclude partial reads. Whole-file batches overlap activity categories. Small samples and differing test scopes limit conclusions.

## Recommendation

Test a conditional handoff. If the draft passes and the author has finished the requested work, preserve it without a forced extra edit. For failing drafts, include a compact list of changed files, test project and relevant diagnostic locations. Run the suite again after the first correction. Evaluate this against the unconditional reserve on the same SDK and retain independent final grades. Passing participant tests alone do not establish complete coverage.

See [protocol](README.md), [trial metrics](results.csv), [activity counts](activities.csv) and [pins](pins.json).

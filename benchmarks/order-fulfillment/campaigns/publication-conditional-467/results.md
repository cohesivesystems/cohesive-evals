# Conditional versus unconditional repair (#467)

**Both policies finished with 5/5 official application passes and 5/5 passing participant suites.** The conditional policy produced all five requested submission guides, while the unconditional policy produced none. Mean charged usage fell 8.4% with conditional repair. Gross usage and mean elapsed time increased. The sample is five pairs on one warehouse task.

| Outcome | Unconditional | Conditional |
|---|---:|---:|
| Clean draft suite pass | 3/5 | 3/5 |
| Failed draft recovered | 2/2 | 2/2 |
| Previously passing draft regressed | 0/3 | 0/3 |
| Final suite pass | 5/5 | 5/5 |
| Official application pass | 5/5 | 5/5 |
| Final file checklist complete | 0/5 | 5/5 |
| Median charged tokens | 41,491 | 37,181 |
| Mean charged tokens | 41,473 | 37,989 |
| Median repair tokens | 9,069 | 3,822 |
| Median gross tokens including cache | 507,699 | 592,679 |
| Median elapsed seconds including checks | 156.2 | 156.4 |
| Mean elapsed seconds including checks | 154.7 | 171.7 |
| Median net production / test LOC | 33 / 177 | 32 / 154 |
| Median official reads | 13,702 | 13,689 |

## Where the policy helped

No draft included the required migration and test instructions at handoff. All five conditional submissions ultimately included the compiled application's --migrate invocation and publication-test in SUBMISSION.md. All five unconditional submissions omitted the file. This checklist is separate from the official grade. Conditional feedback explicitly names missing commands, so the comparison cannot separate the effect of that reminder from the other policy changes.

The three conditional authors with passing drafts received documentation-only feedback. Each added instructions without editing production or tests. Their clean rechecks passed and the controller stopped early. Two of the three unconditional authors with passing drafts edited tests. No author in either arm changed production code after handoff. The immediate stop path for a fully complete draft was exercised offline only.

| Repeat | Unconditional draft | Conditional draft | Conditional recheck | Charged unconditional | Charged conditional | Difference |
|---|---|---|---|---:|---:|---:|
| 1 | Pass | Build failure | Behavioral failure | 41,491 | 43,109 | +1,618 |
| 2 | Build failure | Pass | Pass | 41,437 | 34,543 | −6,894 |
| 3 | Invalid scan report | Pass | Pass | 42,204 | 37,181 | −5,023 |
| 4 | Pass | Behavioral failure | Cutoff | 40,195 | 40,450 | +255 |
| 5 | Pass | Pass | Pass | 42,038 | 34,660 | −7,378 |

In repeat 1, the first correction resolved a nullable reference compilation failure. The clean recheck revealed a replacement count that included an earlier edit to the same location. The author scoped the test to the current correction and final replay passed. In repeat 4, only 3,372 charged tokens remained at handoff. The author revised record matching but the budget interrupted the command before a completion event. The independent final replay checked that correction and passed. Four of five conditional sessions received an in-session recheck.

## Cost and interpretation

The median paired change was −5,023 charged tokens. All three savings occurred where the conditional draft already passed. Both conditional drafts requiring a code repair cost more than their paired controls. Draft quality varied before treatment. The outcome supports a targeted documentation step for passing drafts. It provides little evidence for a general repair advantage.

The 40,000 charged-token meter counts uncached input plus output. It stops after a usage update, so the final request can overshoot. All five unconditional sessions and the two conditional sessions with failed drafts crossed the threshold. The median repair cost fell 58%, while median gross tokens rose 17%. Extra clean checks took 11–16 seconds each. Gross tokens include cache and do not measure the charged budget.

| Diagnostic | Unconditional | Conditional |
|---|---:|---:|
| Sessions with an observed author-issued pass | 3/5 | 5/5 |
| Median seconds to first such pass | 138.5 | 126.3 |
| Median tokens immediately before / after first pass | 32,969 / 34,430 | 31,986 / 32,146 |
| Mean whole-file source bytes | 16,175 | 14,592 |
| Mean broad inspection tokens | 9,080 | 7,585 |
| Mean SDK discovery tokens | 3,993 | 6,808 |

Author command timings exclude controller-issued passes and use separate medians among successes. An author-issued pass can precede further edits and a failing handoff. Whole-file and activity measures overlap. Both arms used identical ranked discovery and prompts, the same SDK, seed 467, and the same cumulative deadline and token policy.

For a follow-up, give both arms the identical missing-file checklist. Compare early stopping after a clean correction against continuing with the remaining balance. Keep the independent final suite replay.

[Protocol and reproduction](README.md) · [Trial metrics](results.csv) · [Activities](activities.csv) · [Pins](pins.json)

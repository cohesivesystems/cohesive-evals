# Evolving Load Search

**Draft for review · COH-166 · stages 8–14**

Does maintaining a working application become cheaper as its relationships change? Measure the effort to deliver each correct change and how often earlier behavior breaks. The [earlier study](../authors/LOC.md) found shorter Cohesive submissions. The [reader experiment](../authors/readers/README.md) saw every edit pass. Neither establishes what happens after several changes to the same code.

Review the [business requirements](requirements.md) and the [acceptance table](obligations.md) together. The labels in the table are stable case IDs. They do not prescribe tests or SDK features.

## Decisions to review

| Stage | Proposed behavior | Why it matters |
|---|---|---|
| 8 | Show a nullable customer reference exactly as stored. | Establish a small change with no new relationship. |
| 9 | Show the customer's account manager. | Add a shared, optional lookup reached through another entity. |
| 10 | Prefer a customer-specific facility name. | Distinguish a missing override from a missing facility and limit who is affected. |
| 11 | Keep the primary equipment field and list additional assignments separately. | Preserve existing clients while supporting multiple pieces of equipment. |
| 12 | Hide cancelled stops from search. | A hidden stop must be able to reappear with current data. |
| 13 | Make dispatch notes follow their shipment. | The owner can change without a note event. |
| 14 | Publish a separate route summary per load. | Check consistency and update scope across two outputs with different dependencies. |

Stage 13 changes business ownership on a fresh schema. Stage 14 gives each output its own publication and retry boundary. Neither stage asks for a live schema migration or a distributed transaction. These are proposed scope decisions.

## Pilot design

Compare conventional C# and Cohesive C# with GPT and Claude. Pin Cohesive to [cdf7180b](https://github.com/cohesivesystems/cohesive/commit/cdf7180bf325fcb5dc68340dcdb2e91af9aec20b) from the [baseline manifest](https://github.com/cohesivesystems/cohesive-evals/blob/19e7da6d2e7a1d5a30d27412139b8d853ecc3ada/relations/sequence/materialized-view/twelve/sdk-baseline.json). Requalify both stage 7 starters and each later reference against the same obligations. Record package hashes. If an SDK capability is missing, document the unsupported case and resolve it before freezing inputs. Changing the SDK starts a new cohort.

Run two separate comparisons. Each new session sees the cumulative requirements through its current stage, the updated public contract and schema, and one editable Search.cs. Keep future stages, grading cases and historical answers private. Use the same tool permissions, budget and feedback rules within each model. Record model versions and all supplied material, including any SDK guide, before launch.

1. **Independent changes.** Start each stage from the reviewed passing reference for the preceding stage in that arm. Estimate the cost of that change on a known-good starter.
2. **Cumulative changes.** Start from the same stage 7 reference. Pass the submitted source forward verbatim in a fresh context, even after a behavioral failure. A build failure with a usable source file also carries forward. If no usable source remains, record where the chain stopped and mark later stages unattempted. Never silently substitute a reference or disclose hidden failures.

For a first pilot, use one attempt per model, arm, stage and comparison. Share the stage 8 attempt because both starters are identical within an arm and model. That gives 4 shared starts plus 24 independent and 24 cumulative follow-ups, at most **52 sessions**. Count shared starts once in pooled totals. Rotate arm order and pair by model and stage. This pilot estimates feasibility and exposes failure modes. It cannot establish population success rates.

## How to interpret the results

- Report complete stages, the first broken stage in each chain, and new versus inherited obligations passed. A regression requires evidence that the earlier behavior passed before and failed after the edit. Track persistent failures and repairs separately. Exclude deliberately replaced behavior from regression counts.
- Report build failures, budget stops, unsupported capabilities and infrastructure failures separately. Grade available source at budget stop. A failed build prevents behavioral grading. Show all attempts alongside successful-pair cost comparisons.
- Record uncached input, output, charged tokens, elapsed time, tool calls and tool output bytes. Report cumulative costs through the same stage, including failed attempts.
- Use the [existing line-count convention](../authors/LOC.md) for final code, net growth and lines added plus removed. One editable file makes file count uninformative. Instead, have reviewers mark which responsibilities changed with line evidence (reading, projection, affected-root selection, persistence and recovery). Count each responsibility once per edit and retain disagreements.
- Compare each model separately. A shorter solution with higher authoring cost or more regressions is a tradeoff worth reporting. Keep runtime performance and the earlier campaigns separate.

## Review boundary

This proposal covers semantics and measurement. After review, build the shared contracts, both references and the independent scorer. Before authoring runs, qualify each stage with clean references and deliberate defects, agree on the model and budget settings, and review what will be shared externally.

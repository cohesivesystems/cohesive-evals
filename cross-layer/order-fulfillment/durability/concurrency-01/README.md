# Concurrent independent admissions

[Issue #210](https://github.com/cohesivesystems/cohesive-evals/issues/210) adds a separate grade to new matched Cohesive turns, including the guides-only condition. The [task](../../full-stack/driver/matched_durability.py) now allows simultaneous independent intents. The current fixture includes the [bounded Storage retry package](../shared-stock-02) in the offline feed and both observer locks. [Input hashes](source.json) cover the changed project, lock and package. Historical packets and scores stay intact.

## Paired results

The updated package passed all 24 cases across 12 frozen submissions. Every updated case also retained the outcomes and ledger after the second restart and replay. Each row counts whole six-order cases.

| Supply | Original Storage 3fa9fad4 | Updated Storage 889c0c58 |
| --- | ---: | ---: |
| Ample | 0/12 passed | 12/12 passed |
| Scarce | 0/12 passed | 12/12 passed |

The updated cases returned 72 successes with ample inventory. Scarce cases returned 24 successes and 48 domain rejections. All six requests were acknowledged even when only two could fit.

On the original package, 23 cases returned at least one unexpected terminal response. Across these cases 82 results were HTTP 500 ExecutionFailed and nine were HTTP 422 services.process.notCompleted. The [remaining ample case](original/example-gpt1.json) missed the shared deadline. It retained receipts and a named timeout, so its six outcomes are excluded from response counts. These responses alone do not establish the underlying cause for every failure.

A [separate cold build](smoke.json) of the new author fixture with the example-claude1 patch passed the caller, concurrency and 11 recovery checks including capacity. The runnable Echo example also passed. These checks are excluded from the paired counts.

## What counts as a pass

The [grader](../../full-stack/driver/concurrency_audit.py) uses the ordinary application and the same fixed local identity as the recovery task. Each case has a fresh PostgreSQL database and scheduler. Six client threads wait at a barrier, then each sends one HTTP POST for two units of the same SKU. The six request IDs and draft orders are distinct. This creates concurrent client demand. Host scheduling and commit order are uncontrolled.

1. Require six HTTP 202 responses with distinct operation identities and valid local result URLs. Kill the host after acknowledgment.
2. Restart and poll all saved URLs under one 120-second deadline before resubmission. Require the outcomes below. Any winning orders are legal.
3. Read all stock, order states and reservations directly from PostgreSQL. Each winner must be submitted with exactly one matching two-unit reservation. Every rejected order must remain in Draft without a reservation.
4. Kill and restart again. Check each retained result, identical admission receipt and changed-quantity HTTP 409 conflict. Verify that the ledger stayed unchanged.

| Starting units | ReservedAndSubmitted | InsufficientStock | Final units |
| ---: | ---: | ---: | ---: |
| 12 | 6 | 0 | 0 |
| 5 | 2 | 4 | 1 |

Both domain outcomes require HTTP 200. A terminal engine error fails the case. The separate `concurrency.json` reports the first failed check per case. A failed prerequisite stops that case. Build and setup errors stay separate. The grade covers two bursts of equal-sized requests. It makes no claim about sustained contention, fairness, variable quantities or multiple hosts.

## Reproduction

Use the [pinned prerequisites](../example-02#reproduction), set PYTHONPATH to the repository root, and run from the [driver](../../full-stack/driver). Repeat with each [archived session](../example-02) name.

```sh
python3.13 concurrency_audit.py guides-claude1 /tmp/original.json
python3.13 concurrency_audit.py guides-claude1 /tmp/refresh.json --refresh
```

The [original](original) and [updated](refresh) runs reapply the same verified submission patch. The updated replay then pins Storage 889c0c58 using the [project and lock overlay](../shared-stock-02/storage.patch). No model calls are involved. These are supplementary measurements of work authored for sequential independent intents. One run per case per submission cannot establish a failure rate for a model. Counts can vary across runs.

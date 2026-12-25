# Does a bound view explanation help maintain delivery code?

Development comparison for [#327](https://github.com/cohesivesystems/cohesive-evals/issues/327), following [the six earlier pairs](../inspection/README.md). The four [inputs](inputs) introduce new mixed-feed packet failures on the earlier Load Search view. All use the same task, declaration, build inputs and [SDK 483b79ba](https://github.com/cohesivesystems/cohesive/releases/tag/eval-explain-483b79ba). These cases are new to the participants. The system and grader were used in development, including a fix triggered by the retained wide-collection control. Reserve independent applications for a frozen comparison.

One fresh GPT 6.2 Sol author per condition per input. Source includes SDK XML and offline builds. The paired author also receives the entire first page from the published CLI on the trusted original view. Charge the extra prompt. No prior conversation, extra guides, MCP, external network from the workspace, database access or grader feedback. Use the earlier 60,000 uncached input plus output token limit and 45 minutes. Retain the first overage. Shuffle pairs with seed 1008, alternate which arm starts first, dispatch two pairs at a time. No selective repeats. Report controller, build, infrastructure and runtime failures separately.

Primary outcomes are exact fault set and passing the entire database panel, including preserving the clean file unchanged. Score strict line locations, five original write predictions, submitted regression expectations, shell bytes, XML command mentions and charged tokens separately. Keep pairs together. Each ticket contains correlated reports and shares code with other tickets. This tests supplying a known explanation, with no estimate of discovery or the incremental effect over a previous version.

| Ticket | Confirmed reports |
|---|---|
| 1 | Dropped first move, cross-type key collision, duplicate rewrite |
| 2 | Clean |
| 3 | Ignored deletion, independent commits |
| 4 | Dropped first move, ignored deletion, duplicate rewrite |

[Fixed expectations and sites](../maintenance_run.py) are checked on the original files before dispatch. Both key-grouping symptoms can have the same site. For split transactions accept opening the other connection, starting that transaction or applying outside it. Fail a regression submission unless its nonempty expectations pass the clean trace, fail on all confirmed symptoms and pass the final trace. These are trace assertions, without a separate isolated-mutation score.

[The independent grader](DeliveryChecks.cs.txt) observes committed writes on a separate connection. It checks resulting documents, bounded reads, a rollback followed by retry, concurrent redelivery and an optional lookup arriving late. It then retains the original 16 checks, with the earlier reverse-scan classifier. A passing grade alone does not establish behavior for every possible concurrent schedule.

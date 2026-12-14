# Refund delivery with the capability index in the starter

**Neither submission used the SDK delivery worker.** The CLI-only author saw the guide's filename. The MCP author read the entire index, consulted the CLI for local transactions and used Cohesive transitions. Both wrote polling and HTTP recovery code.

[Protocol fixed before inference](PROTOCOL.md) · [Starter](COHESIVE-EXAMPLE.md) · [Report](report.json) · [Reproduce](../../../settlement/README.md#passive-capability-index)

[Post-session SDK replay](sdk-delivery/README.md) registers both effects and replaces the MCP submission’s custom worker in a separate copy.

## What changed from #233

We added all 11 cards from the published CLI, in alphabetical order, to the existing guide. Within each arm the guide digest is the only dispatch difference. The [task](../../../settlement/task.md), payment application and data, application SDK and analyzer (`6d792c0b`), [development tools](../settlement-03/tools.json) (`e6cd53e7`), model and limits stayed fixed. Each session started fresh. We froze both applications before grading.

| Available tools | [Earlier pair](../settlement-03/README.md) | This pair |
| --- | --- | --- |
| CLI | Read the guide. Custom worker. | [Trace](cohesive/events.jsonl.gz) line 3 lists the filename. No guide contents or CLI invocation observed. [SQL](cohesive/submission.patch#L213-L225) selects work for a [custom worker](cohesive/submission.patch#L267-L345). |
| CLI + MCP | Read the guide. Looked up delivery and registered both routes with the SDK worker. | [Trace](cohesive-mcp/events.jsonl.gz) line 9 contains all cards. Line 18 runs `cohesive learn postgres-transactions`. Lines 56 and 87 inspect the settlement entity. [Prepared transitions](cohesive-mcp/submission.patch#L255-L257) handle admission and completion. The [worker](cohesive-mcp/submission.patch#L409-L487) still manages HTTP delivery. |

The MCP workspace also named `RequestEffect` and `DeliverFrom` at lines 11, 44 and 55. Its [suggested topic](https://github.com/cohesivesystems/cohesive/blob/e6cd53e78efc26a982146395e158397f8e48bc86/src/adapters/Cohesive.Adapters.Mcp.Development/DevelopmentTools.cs#L35-L36) was `provider-requests`. Neither trace shows a delivery-specific lookup. Exposure, lookup and working adoption are distinct observations. With one new session per arm, we cannot infer a causal effect from the change in worker choice.

## Would the SDK have accepted the model?

The MCP application [constructs a refund receipt](cohesive-mcp/submission.patch#L373-L375) from the pending capture reference and the provider's refund reference. Its [guard](cohesive-mcp/submission.patch#L155-L162) requires the stored and supplied capture references to match. Its [offline check](cohesive-mcp/submission.patch#L538-L553) rejects a mismatched source without changing the order's settlement.

In a disposable copy we tried [registering both effects](compatibility/Program.cs) against those unmodified transitions. [Capture registered and refund failed](compatibility/output.txt). The [SDK](https://github.com/cohesivesystems/cohesive/blob/6d792c0b/src/Cohesive.Transitions/Compilation/TransitionAdmissionAnalysis.cs#L29-L42) separates independent conjuncts, but this equality needs both state and the incoming receipt. Splitting the surrounding ANDs cannot remove that dependency.

This check establishes a registration constraint. It does not establish why the author chose a worker. The author never attempted this registration. The check exercises no HTTP transport. The [subsequent replay](sdk-delivery/README.md) checks both completion with the original request reference and rejection of a wrong source.

## Qualification

Each submission passed both crash schedules, including four refund retries during the outage. Each schedule recorded one POST per operation and one committed capture and refund per arm. Both passed 64 seeded replays over four restarts, the retained payment checks, 3,452 offline lifecycle observations each and the submitted checks.

In the [CLI-only](cohesive/control/without-refund-delivery.patch) and [MCP](cohesive-mcp/control/without-refund-delivery.patch) controls we removed only the refund branch of each pending-row query. Both recovered capture and then failed `commit-refunds` with no refund requests. These observations show the custom queries drive delivery in this scenario.

## Scope

This trial studies finding, selecting and actually using an SDK capability. [Order Details](https://github.com/cohesivesystems/cohesive-evals/pull/208) and [Load Search](https://github.com/cohesivesystems/cohesive-evals/pull/219) cover performance and comparative authoring costs. [The recovery tooling study](https://github.com/cohesivesystems/cohesive-evals/pull/221) compares documentation and output limits. The original meters remain in the session archives for budget verification.

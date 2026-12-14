# Finding and using durable delivery

The MCP author used Cohesive to deliver both processor requests. The CLI-only author wrote a worker. **Neither author invoked the CLI.** Both read the [same guide](COHESIVE-EXAMPLE.md), at transcript lines 7 and 6 respectively. One session per arm cannot tell us why either chose its approach.

| Fresh author session | Positive input growth | Output | Charged | Shell / MCP calls | Application C# added / removed |
| --- | ---: | ---: | ---: | ---: | ---: |
| [CLI available](cohesive/submission.patch) | 18,031 | 8,950 | 26,981 | 15 / 0 | 269 / 0 |
| [CLI and MCP available](cohesive-mcp/submission.patch) | 41,851 | 14,223 | 56,074 | 29 / 20 | 281 / 3 |

Both started with the same payment code, approved and declined orders, search snapshot, ledgers and application packages from the [previous MCP starter](../settlement-02/cohesive-mcp/dispatch.json). Both had the [published CLI](https://github.com/cohesivesystems/cohesive/releases/tag/eval-discovery-e6cd53e7) mounted read-only and the same updated guide. The second also had semantic MCP tools and the existing snapshot refresh instructions. The [task](../../../settlement/task.md), model (`gpt-6.2-sol`), 60,000 growth tokens and 45 minutes were fixed. We froze both submissions before grading. Line counts include only `src/**/*.cs` in each patch.

## What reached the worker

- **CLI available.** [SQL](cohesive/submission.patch#L212-L230) selects pending rows. An [application worker](cohesive/submission.patch#L271-L347) polls, looks up each key, submits on a miss and updates attempts and receipts.
- **CLI and MCP.** The [trace](cohesive-mcp/events.jsonl.gz) shows `learn` for entity delivery and provider requests at lines 14–15, then lookups including `RequestEffect` and `DeliverFrom` at 19–22. The author [kept both handles](cohesive-mcp/submission.patch#L102-L109), [bound both routes](cohesive-mcp/submission.patch#L270-L288) and [registered the hosted worker](cohesive-mcp/submission.patch#L396-L398). The app still owns the mapping, schema, capture admission and reads. [Refund admission](cohesive-mcp/submission.patch#L355-L359) uses a local transition. [Offline tests](cohesive-mcp/submission.patch#L446-L480) exercise the new transitions.
- **Earlier observation.** In [#225](../settlement-02/README.md#mcp-discovery-repeat) the author discarded both handles and kept a custom worker. The updated analyzer flags those statements in a separate [SDK check](https://github.com/cohesivesystems/cohesive/pull/760). Both fresh sessions kept the original `6d792c0b` analyzer. The newer CLI and server use `e6cd53e7`.

Of the 29,093 extra tokens charged, 23,820 were positive input growth and 5,273 were output. In the MCP session, 4,720 input tokens followed lookup-only intervals, 21,434 followed shell-only intervals and 10,844 followed mixed actions. These are usage boundaries. They cannot isolate the cost of a particular tool or attribute the difference to MCP.

## Checks

Each submission passed the two-crash run with 16 racing POSTs and the three-crash run with 20, including four retries during the outage. The processor received exactly one POST for each operation in each crash run. This observation does not guarantee exactly-once transport. Both passed 64 seeded replays across four restarts, retained payment, 3,452 offline lifecycle observations each and the authors' tests.

**Negative controls.** After freezing, we kept admission and capture intact and disabled refund delivery alone in separate copies. The [custom worker control](cohesive/control/without-refund-delivery.patch) changed only its pending-row query. The [SDK control](cohesive-mcp/control/without-refund-delivery.patch) removed only the refund binding. Each recovered the capture and then failed `commit-refunds` with one committed capture and zero refund calls. This checks that both delivery paths were active.

[Report](report.json) · [Tool pins](tools.json) · [Reproduce](../../../settlement/README.md#shared-sdk-discovery)

# From warehouse orders to external commitments

**All six frozen applications passed the product checks.** Each payment author started from its own application's real reservation, restored with PostgreSQL, Elasticsearch and the original provider ledger. Every arm recovered one reservation and one payment decision per intent after a lost reply. No repaired application entered the next task.

| Growth tokens charged | Conventional | Cohesive | Cohesive + MCP |
|---|---:|---:|---:|
| [Partner reservation](../../../partner-reservation/task.md) | [17,878](partner-reservation/conventional/session/submission.patch) | [31,799](partner-reservation/cohesive/session/submission.patch) | [61,511¹](partner-reservation/cohesive-mcp/session/submission.patch) |
| [Payment authorization](../../../payment/task.md) | [25,066](payment/conventional/session/submission.patch) | [31,207](payment/cohesive/session/submission.patch) | [61,482¹](payment/cohesive-mcp/session/submission.patch) |
| Total | **42,944** | **63,006** | **122,993** |

¹ The controller interrupted both MCP sessions on the first usage update crossing 60,000. We count the entire last update. The first submission retained the earlier migration command but did not update its guide for reservations. All submitted tests passed when rerun, including its new Python test.

**Where the extra tokens went.** Across both tasks, MCP used 59,987 more charged tokens than code-only. Positive input growth accounted for 59,085 and output for 902. The MCP author made 52 shell calls and 11 MCP calls. Code-only made 36 shell calls. The meter cannot attribute the difference to tool responses alone. There is one fresh session per arm and task, and the authors inherited different code. This is development evidence.

## What the authors reused

Conventional and code-only used application-owned HTTP lookup, retry and submission in both tasks. The MCP author used `BindIdempotentJson` for reservations and a typed transition for completion. It kept intent storage, the provider key and polling in application code. For payment it used `PostgresLocalTransition.ApplyAsync` to commit the decision but wrote HTTP reconciliation by hand. Its only SDK symbol lookup in this turn was for that local transition method.

The [post-session replay](payment/cohesive-mcp/typed/submission.patch) uses the existing typed failure binding for a processor that can return a receipt or a 422 decline. The application still validates the decline code, maps the disposition, and owns durable admission and scheduling. One registration reuses the reservation handler to send Content-Length to the submitted test fixture. The independent processor also accepts chunked requests.

The replay adds 31 lines and removes 44 across the worker and its registration. It passed the same migration, submitted tests and independent checks. It carries no authoring score. A useful next test is whether a general example of a retained business rejection helps an author find this binding without changing the product request.

## What was checked

- All six unchanged starters failed at the expected missing endpoint. The reservation check races four requests, drops a committed response and kills the app. Cold restore checks the exact provider reference, revision 1, prior reviews, three pages and their physical versions.
- Payment races 16 requests across approval, decline and replay. A separate fresh processor loses the decline reply before a crash. All three submissions and the replay retained the decline, rejected a different amount, and left the inventory ledger unchanged.
- Each task adds a separate 64-command wire workload over six orders and four restart groups. Payment produced two approvals and four declines in each run. Each application also passed 3,452 retained offline lifecycle observations.
- All three final payment apps and the replay also passed the original warehouse reassignment check on the earlier stores. Three review IDs survived replay and restarts, the unrelated page stayed at version 1, and the 1,024-ticket import remained complete.
- The two native arms ran the same independent Assurance and Simulation models. Reservation explored 12 states and 108 edges, payment 22 states and 198 edges. Each ran 64 deterministic 32-step schedules and caught its deliberate defect. These bounds apply to the models. The process-kill tests exercise the actual apps.

The [warehouse run](../warehouse-01/README.md) supplied the original three parents. The [Integrations package](https://github.com/cohesivesystems/cohesive/releases/tag/eval-integrations-bfed4d41) extends the frozen SDK at bfed4d41 without replacing the 28 existing packages. The separate [publication worker change](https://github.com/cohesivesystems/cohesive/pull/665) was excluded from all six runs and the replay.

[Protocol](protocol.json) · [Report](report.json) · [Reproduction](REPRODUCE.md)

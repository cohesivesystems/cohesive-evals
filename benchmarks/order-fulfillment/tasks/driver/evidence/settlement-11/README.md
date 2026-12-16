# Settlement on the updated payment checkpoint

**Both authors used atomic Processes for capture and refund. Neither created a `PaymentSettlementStore`.** Both still mapped POSTs explicitly and wrote a SQL polling loop. In [#260](../settlement-10/README.md) both wrote a settlement store and the MCP author used SDK delivery.

| Decision | CLI | CLI + MCP |
| --- | --- | --- |
| Admission | [One Process](cohesive/submission.patch#L201) branches on the refund flag | [Two Processes](cohesive-mcp/submission.patch#L209) share a route binding helper |
| Capture | [Creation transition](cohesive/submission.patch#L133) takes generated keys | [Creation transition](cohesive-mcp/submission.patch#L149) derives keys from the authorization |
| HTTP | [BindAtomicService and MapEntityApi](cohesive/submission.patch#L239) | [BindAtomicService and MapEntityApi](cohesive-mcp/submission.patch#L249) |
| Delivery | [Typed HTTP requests](cohesive/submission.patch#L309), [SQL selection](cohesive/submission.patch#L373) | [Typed HTTP requests](cohesive-mcp/submission.patch#L320), [SQL selection](cohesive-mcp/submission.patch#L380) |
| Growth charge, #260 → here | 41,328 → [60,571](cohesive/session.json) | 60,177 → [60,387](cohesive-mcp/session.json) |

Both lock the order before checking for an existing settlement. Both use prepared transitions to record receipts. The GET uses the mapped entity repository. Each POST adapter still decodes the terminal outcome and maps the status itself. Neither chose the grouped `Subjects` API.

## What changed before inference

We applied [eight C# file changes](starter/delta.json) to the payment starter, with no settlement code. The [admission Process](starter/authorization.patch#L91) reads the order, existing authorization and reservation. [Storage mappings](starter/authorization.patch#L492) replace `PaymentAuthorizationStore`. [Service binding](starter/authorization.patch#L128) uses the generic typed GET. The POST keeps its existing exact amount parser because the published `Subjects.Post` takes a route ID alone. A [typed provider request](starter/authorization.patch#L468) handles both successful authorizations and retained 422 declines. The worker still owns polling and retry scheduling.

The [CLI trace](cohesive/events.jsonl.gz) returned the payment Process at line 6 and the provider guide at 15. The [MCP trace](cohesive-mcp/events.jsonl.gz) returned the payment Process at 5 and the standalone `atomic-service` guide at 12. Neither #260 author opened that full topic.

The applications followed both the starter's atomic admission pattern and its manual HTTP and polling patterns. One pair cannot tell us which change drove those choices. Both stopped on the first usage update above the 60,000 growth budget. These totals are censored by the limit.

## Qualification

Before freezing, the first live check found a 500 on an unknown order because the adapter could not decode a named admission outcome. Adding the string enum converter restored the expected 404. The [authorization](starter/grade.json), [lost decline](starter/decline-fault.json) and [64-command](starter/wire.json) results then matched the original payment checks. [Two migrations](starter/upgrade.json) preserved the approved and declined orders, their references, revisions and provider ledgers across restarts.

After both submissions were frozen, each passed the [independent checks](report.json) including two- and three-crash schedules, four pending retries, 64 seeded wire replays, 3,452 lifecycle comparisons and retained payment behavior. The [CLI](cohesive/submitted-tests.json) and [MCP](cohesive-mcp/submitted-tests.json) submitted checks passed. The processor saw one POST per operation in each crash schedule. This observation is limited to these runs.

Removing refund selection from the [CLI](cohesive/control/without-refund-delivery.patch) and [MCP](cohesive-mcp/control/without-refund-delivery.patch) workers caused both to fail at `commit-refunds` with one capture and no refund traffic.

[Pre-session protocol](PROTOCOL.md) · [Reproduction](../../../settlement/README.md#settlement-after-modernizing-payment-authorization)

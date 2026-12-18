# Warehouse pause with service checks during export

The clearest change was in [2 source](submissions/2-source.patch). The author ran the ordinary development export, saw a diagnostic about unreachable rejection handling and corrected approval before refreshing the snapshot. This worked without the CLI. The submission passed all 13 pause and 14 inherited checks, including three observed races where the pause took effect first and the competing operation returned 409. None of the four #353 submissions reached live behavior.

[Protocol](protocol.md) · [Assignment](pins.json) · [First grades](results.json) · [Command evidence](export-evidence.json) · [Reproduce](REPRODUCE.md)

The [post-session SDK replay](registration/README.md) caught two startup failures offline and the third with read-only PostgreSQL preparation. It preserves all first grades.

## What changed

The [starter](starter.patch) opts into service checks for the partner and payment APIs. The exporter runs the built host in offline check mode before writing documents. The host binds the real services and exits before migration, listener startup or worker execution. A failed build or check leaves the existing snapshot in place.

We kept the [#353](../check-discovery/README.md) ticket, guide, SDK and CLI `6004aac1`, controller, GPT 6.2 Sol, checkpoints and grading rules. Both arms can export. Only the CLI arm can invoke `cohesive check` directly. Three authors added their new service to the starter checks. The second CLI author extended the existing partner service.

## What the authors saw

| Slot | #353 first obstacle | New first grade | Charged tokens, #353 → repeat |
|---|---|---|---:|
| [1 source](submissions/1-source.patch) | Optional reservation partition | Setup stopped at unbound identity field `id` | 60,717 → 60,356 |
| [1 CLI](submissions/1-cli.patch) | Migration failed | Same PostgreSQL 42601 error, DDL and parameterized insert in one prepared statement | 62,549 → 60,190 |
| [2 CLI](submissions/2-cli.patch) | Build failed on Boolean `.Outcome` | Setup rejected two success kinds, 202 and 204, in one mapping | 60,786 → 61,056 |
| [2 source](submissions/2-source.patch) | Optional order partition | 27/27 passed | 61,131 → 63,497 |

All four tried the export, up from three in #353. Two reached a structured report and published a new snapshot. The two other authors saw compiler errors or exceptions during registration. Their final edits came after their last export attempt. We recorded a separate offline run on each frozen tree. For example, the final 1 source copy reported both the missing identity mapping and the unreachable rejection. Those findings came after the session.

**2 source.** Command 15 produced `processes.unreachableRejection` on `partner/approve-recovery`. Strict transition refusal would abort before the branch returning a conflict. Command 17 selected one of the suggested policies, then exported successfully with all three services passing.

```csharp
var approved = await process.Transition(domain.ApprovePartnerRecovery, input.IncidentId,
    new PartnerRecoveryApproval(input.Actor, policy.Paused),
    onRejection: TransitionRejection.ReturnOutcome);
if (!approved)
    return PartnerAdmission.Conflict;
```

**1 CLI.** This author ran `cohesive check --help` in command 20, then a project check in 21 and the export in 22. Both checks passed. The author had switched to `TryTransition` in command 18, before the direct check. This was the sole direct user across these two new CLI sessions, compared with zero of two in #353. Service checks do not execute migration SQL.

## The guarded partition key

In both #353 source submissions a guard already handled a missing entity. The next point read still failed binding. The SDK models [`EntityPointReadResult<TEntity>.Entity`](https://github.com/cohesivesystems/cohesive/blob/6004aac16b5c804f60e45a7065c41ea3682e4717/src/Cohesive.Processes/Authoring/EntityPointReadAuthoring.cs#L69) as optional. Its [expression analyzer](https://github.com/cohesivesystems/cohesive/blob/6004aac16b5c804f60e45a7065c41ea3682e4717/src/Cohesive/Model/Expressions/ExprAnalyzer.cs#L1255-L1265) propagates that optionality through a member path such as `reservation.Entity.Partition`. The earlier branch does not refine the type of the next expression. Keep the existing missing-row behavior and [narrow the receiver](https://github.com/cohesivesystems/cohesive/blob/6004aac16b5c804f60e45a7065c41ea3682e4717/src/Cohesive.Analyzers/ProcessComputationSourceGenerator.cs#L5914-L5928) at the use site.

```csharp
var policy = await process.PointRead(domain.PartnerCommitmentPolicies,
    process.RequireValue(reservation.Entity).Partition);
```

On [isolated copies](controls.json) the [reservation](controls/reservation.patch) and [order](controls/order.patch) changes each cleared the partition error and allowed both services to pass export. In the order case [handling rejection](controls/handle.patch) first exposed the partition error. These are binding checks on separate copies. We retained all original grades. The fresh 2 source author used a fixed policy ID and required the policy read itself.

## Measurement limits

| Slot | Commands | Shell output bytes | Visible source files |
|---|---:|---:|---:|
| 1 source | 23 → 21 | 198,542 → 191,769 | 10 → 11 |
| 1 CLI | 23 → 26 | 186,887 → 185,764 | 13 → 11 |
| 2 CLI | 23 → 30 | 207,607 → 207,247 | 11 → 13 |
| 2 source | 25 → 20 | 217,458 → 198,277 | 15 → 12 |

All eight turns crossed the 60,000 uncached-input-plus-output limit before 45 minutes. Charges include the final metering update. Differences in overshoot cannot establish savings. Captured output is missing for command 23 in 1 CLI and command 20 in 2 source. Shutdown warnings occurred during the first pair. All charges reconciled and the frozen patches reproduced the workspace hashes.

Both authors who refreshed the snapshot ran the existing application tests successfully. Only 2 source added a regression script. We have no evidence it ran. No author provided the requested handoff, so all scored 0/5 on documented dependencies.

The reference passed all 27 schedules, including an [isolated retry](reference-retry.json) after an Elasticsearch connection failure in the inherited fixture. All six deliberately broken controls failed their intended assertions. Each submission blocked at setup has 26 unobserved schedules. Four fresh turns show one concrete response to an automatic diagnostic. They cannot isolate the effect of export wiring from normal variation between authors.

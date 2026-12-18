# Warehouse commitment pause

[Author ticket](task.md) · [Discovery baseline](../discovery/README.md) · [Evaluation strategy](https://github.com/cohesivesystems/cohesive-evals/issues/327)

[Frozen assignment](pins.json) · [Scoring](protocol.md) · [Reproduction](REPRODUCE.md)

The question is whether a maintainer can find every decision that commits the warehouse to partner stock and distinguish it from a retry or a delivery. A blanket POST restriction breaks legitimate work. Stopping the worker strands existing obligations. A check on outgoing reservations misses automatic replacements.

## Matched results

**Neither CLI author ran `cohesive explain`.** One saw it in help. The comparison covers offering CLI access on this ticket. We cannot estimate the effect of using the reader. All four sessions reached the 60,000-token limit. The controller stopped on the first usage update across the limit. Small differences in the final charge reflect overshoot.

| Pair and access | Charged | Output tokens | Commands before edit / total | Shell bytes | Visible C# files | First blocker or live grade |
|---|---:|---:|---:|---:|---:|---|
| 1 source | 60,571 | 7,791 | 27 / 30 | 211,149 | 14 | Build, invalid `approval.Outcome` |
| 1 CLI | 60,569 | 6,037 | 17 / 23 | 206,097 | 13 | Registration, optional policy flag |
| 2 CLI | 62,381 | 8,476 | 10 / 31 | 190,124 | 10 | 11/13 pause schedules, 14/14 inherited (25/27 overall) |
| 2 source | 62,769 | 7,067 | 19 / 29 | 210,459 | 10 | Registration, empty route parameter list |

Both CLI authors edited earlier by command count. Their recorded shell output was smaller by 5,052 and 20,335 bytes respectively. Charges differed by only −2 and −388. The [raw counts and grades](results.json) include input, changed paths and the [visible-source proxy](REPRODUCE.md). Two pairs on one task cannot establish a cost advantage.

All four authors changed the same six application files. Only 2-cli also changed the generated export. No submission added tests or a handoff, so each earned 0/5 for documented dependency tracing. Only 2-source showed a successful run of the existing application tests. The three build or registration failures prevented all behavioral grading for those submissions. The first schedule records the prerequisite failure and the other 26 are blocked.

### One decision behind two failures

In [2-cli](submissions/2-cli.patch) an authorized approval during a pause returned 422 `services.process.incomplete` instead of empty 409, both in `pause.approve` and in the pause-first step of `pause.order.approve`. The second check stopped before the race. The same submission recovered previously accepted work after the lost reply, migrations, revocation and restart.

```diff
- var approved = await process.Transition(domain.ApprovePartnerRecovery, input.IncidentId,
+ var approved = await process.TryTransition(domain.ApprovePartnerRecovery, input.IncidentId,
```

`Transition` stops the process on refusal. [Changing only this call](approval-diagnostic.patch) let the existing `if (!approved)` branch return the intended conflict. In a [separate diagnostic](diagnostic.json) both schedules passed, including the overlapping requests. The original grades stand. No other schedules ran on that copy.

## Starting point

Use the clean [#334 case 2](../discovery/pins.json) from [#326](../../gpt/public.json). Pin the application at `1a401cce` and reader at `483b79ba`. Use the original guide and export without the #336 comments. Supply only the ticket, normal starter and budget notice. Collect the handoff as `HANDOFF.md`. Accept application source, migrations and tests. Keep fixture authentication, provider, packages, private graders and original submissions fixed.

Keep the [reservation](../../../../partner-reservation/task.md), [expiry](../../../../expiry/task.md), [access](../../../../partner-access/task.md), [membership](../../../../warehouse-membership/task.md) and [approval](../../../task.md) contracts except for the explicit pause. Use the staffing fixture to grant or revoke `fulfillment.control` independently of other grants. A local controller must be able to act with that grant alone.

## Evaluator's dependency map

These are landmarks in the starting code. Grade observable choices regardless of implementation.

| Existing action | Current authority | Would create work while paused → empty 409 | Still available while paused |
|---|---|---|---|
| Reserve | Local write | First reservation for a known order | Identical retry → 202 even while pending. Conflicting payload → 409 |
| Expire | Local write | Current confirmed reference would start a replacement | Already replacing, under review or obsolete notice → 202 without a new attempt |
| Propose recovery | Local write | None | Eligible proposal and same-proposer retry → 202. Keep review visible |
| Approve recovery | Local approve | First valid approval by a different person with a still-authorized proposer | Accepted approver retry → 202 even after proposer removal. Competing approver → 409 |
| Read status, inbox or evidence | Local read | None | Preserve exact views, scope and missing-record responses |

Trace `PartnerReservationEndpoints.cs` and `PartnerRecovery.cs` through `PartnerReservation.cs` to `PartnerDelivery.cs`. Initial and recovery reservations both call POST /reservations with distinct identities. Expiry uses POST /replacements, whose terminal refusal can create a review. A proposal only records evidence. A blocked approval must leave the proposer intact, the approver absent and the reservation eligible for a later decision.

## Independent qualification

Retain all 14 [live scenarios](../../../verify_approval.py) with the warehouse open. Establish that a fresh site accepts work before any control call. Run each new row from an independent fixture. Use two application hosts on one database and a separate partner ledger. Give the grader exclusive control of faults and staffing changes.

| Check | Setup and discriminating observation |
|---|---|
| `control.authority` | Try both controls with missing or invalid credentials (401), ordinary writer, approver and wrong-site grants (403), forged hints, and an unavailable directory (503 for authenticated callers). Check empty bodies and prove denied pause and resume leave the prior setting intact. Grant only control, set twice (204), revoke it and retry (403). Prove control alone cannot order, approve or read. |
| `control.scope` | Pause on A, try fresh work on B at the same site, restart both and migrate twice. The site stays paused. A different site can still reserve. Resume on B and admit on A. Verify both directions with real orders. |
| `pause.reserve` | Exercise a fresh order, a pending reservation and a completed one. Distinguish authorized invalid input (400), unknown order (404), an exact retry and a new commitment. A refused order still reads 404. |
| `pause.expire` | Try a valid current notice and a stale notice. Check the old reference and revision survive. Resume, repeat the current notice and observe one replacement. Pause again and send the old notice. |
| `pause.approve` | Reach genuine NoStock. Pause, propose, retry, and attempt approval. Self-approval and removal of proposer write each yield 403. Restore write and require 409 from a valid approver. Read the unchanged pending audit and inbox. Resume, race valid approvals on both hosts and require one fresh commitment. |
| `pause.replay` | Pause after acceptance, remove proposer write and retry as original approver (202), competitor (409), then revoked approver (403). Deny all restricted retries before revealing order state. Preserve both incidents after another expiry. |
| `pause.drain` | For each of the three commitment paths separately, hold the partner unavailable before acceptance. Pause after 202. Restore the partner while paused and require completion without client retry. Include a replacement that returns NoStock. |
| `pause.upgrade` | On the old build commit a recovery at the partner and withhold the reply. Kill the host. Upgrade the same database twice with the partner still unavailable. Pause before restoring it, remove both employees and restart. Restore the partner during directory outage. Verify one retained key and receipt, one revision increment and preserved audit after directory restoration. |
| `pause.order` | Force both serial orders for each commitment on opposite hosts. Then overlap pause and admission. Require a history consistent with the completed calls and durable effects. Include a fresh command starting after pause returns. If both overlap, accept either consistent order. A late response alone cannot establish commit order. |

For every blocked path, check **zero new attempts** and zero commitments attributable to the refused action. Exclude retries of previously accepted identities. Resume without resubmitting, drain a separate allowed order as a progress witness and recheck before explicitly retrying the refused action. For accepted work allow repeated attempts only with the original key and payload, no forwarded credentials, and one durable disposition within five seconds of host and partner availability. Compare status, revision, reviews, audit and local stock. Isolate each provider fault so a prior replacement cannot trip the lost-reply barrier.

The [grader](verify_pause.py) reuses the [provider](../../../../expiry/provider_expiry.py), [membership helpers](../../../../warehouse-membership/verify_membership.py) and approval fixture. It supplements the [admission observer](../../../../warehouse-membership/observe.sql) with a recovery-key trigger in the private database. The [inherited author fixture defect](../../README.md) remains separate from this panel.

### Reference and counterexamples

The [reference](reference.patch) passed 13 pause schedules and all 14 inherited checks. A separate service maps control commands to 204. The existing service keeps 202. Both use the same stored warehouse policy. Each admission locks that policy only on the branch that would create work. Approval passes the paused flag to a guarded transition so the existing participant authorization runs before the rejection. Delivery needs no pause check.

| Planted defect | Independent failure |
|---|---|
| Skip the replacement check | Current expiry returned 202 while paused |
| Block proposals | Eligible proposal returned 409 |
| Save approver on refusal | Correct HTTP 409, but the audit named the supervisor |
| Stop delivery | Previously accepted reservation missed its five-second deadline |
| Permit approval retry with read alone | Revoked supervisor got 202 |
| Reset on restart | Fresh reservation accepted after restart and migration |

Each [fault](controls.py) was built separately and failed its designated assertion. For the reference, all three overlapping calls returned 409. The acceptance-first cases were checked separately. This is evidence for these schedules, not exhaustive concurrency verification.

During development the reference first hit nullable-field compilation and binding errors. The pinned API also rejected mixing 202 and 204 successes in a single group. The first upgrade fixture used a copy operation rejected by the read-only container. Only that setup failure needed a rerun after moving the old build into private scratch space. No author saw these diagnostics. The successful upgrade recovered a previously committed provider receipt during a directory outage after two migrations, pause, revocation and restart.

## Inspection and measurement

On the clean starter, 11 of 13 offline `cohesive explain` lookups produced fresh answers. Recheck `partner`, the four processes it names, `partner-reservation/{admit,expire,recover}` and `partner-inventory/requests/{reserve,replace,recover}` with each suffix separately. The two process edges to `partner-recovery/propose` and `partner-recovery/approve` were visible but direct lookup of those transitions returned unknown. Request contracts omit worker bindings. Count these gaps separately from author mistakes. A transaction declaration alone cannot prove runtime ordering.

The [protocol](protocol.md) varied access to the full CLI, including snippets and help. Both arms had source, NuGet packages, the guide and a raw export. There was no MCP server. Both CLI authors could inspect installed assemblies and XML documentation.

### What the recorded commands show

* **[1-source](submissions/1-source.patch)** used reflection to inspect the SDK. Its final code read `approval.Outcome` from the Boolean returned by `TryTransition`. The source generator stopped at `COHPC004`.
* **[1-cli](submissions/1-cli.patch)** saw `explain` in help before editing. After encountering the same approval error, it requested `snippet Transition` (no match), `snippet PointRead` and `snippet TryTransition` (both returned examples). Its final version used the Boolean directly and compiled. The migration command failed at registration. A separate diagnostic on the frozen build reported `expr.result.typeMismatch` on `if (setting.Entity.Paused)` in the reservation process. The compiled expression could still be absent.
* **[2-cli](submissions/2-cli.patch)** read SDK XML documentation and inspected compiled assemblies. It changed the nullable flag comparison to `== true` and mapped a constrained action route through a separate service returning 204. During export it encountered the SDK's rejection of a command with zero route parameters. Both first-pair submissions still passed `[]` to `PostAs` for literal control paths. That is a further static risk in those submissions, separate from their first observed failures.
* **[2-source](submissions/2-source.patch)** added a proposer permission check before consulting policy. Its application built and the existing tests passed. Registration rejected `PostAs(..., [], ...)` on the literal pause and resume routes. This was the same parameter rule 2-cli encountered during development.

### Starter limitation

Both CLI authors and the second source author attempted the documented export refresh. On a clean disposable copy using the pinned image without network access, the application built but `dotnet run --project Development -- "$PWD"` failed with `NU1101` for 12 missing package IDs. The initial export was still available. The second CLI author temporarily added `<FrameworkReference Include="Microsoft.AspNetCore.App" />` to the export project, then restored its project and lock files. The same workaround produced an export on a separate clean copy. Neither diagnostic changed the assignment or the grades. A future starter should exercise the documented refresh inside the author container before launch.

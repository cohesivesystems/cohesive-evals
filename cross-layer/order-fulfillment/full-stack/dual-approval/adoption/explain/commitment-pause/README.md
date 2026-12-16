# Warehouse commitment pause

[Author ticket](task.md) · [Discovery baseline](../discovery/README.md) · [Evaluation strategy](https://github.com/cohesivesystems/cohesive-evals/issues/327)

**Design only.** The question is whether a maintainer can find every decision that commits the warehouse to partner stock and distinguish it from a retry or a delivery. A blanket POST restriction breaks legitimate work. Stopping the worker strands existing obligations. A check on outgoing reservations misses automatic replacements.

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

## Independent qualification plan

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

Reuse the [provider](../../../../expiry/provider_expiry.py), [membership helpers](../../../../warehouse-membership/verify_membership.py) and approval fixture. Check the committed admission log as well as subsequent delivery. The existing [admission observer](../../../../warehouse-membership/observe.sql) omits recovery keys. Extend the private observation for that path or supply an equivalent witness. Report a missing race witness as unsupported. Separate build, registration, setup and blocked prerequisites from named behavior failures. The known [author fixture defect](../../README.md) is separate from the independent panel.

Before author runs qualify a passing reference and plant one defect at a time. Require a named failure for skipping replacement, blocking proposals, persisting an approver on rejection, stopping delivery during pause, admitting a revoked retry and losing the pause on restart. The unmodified starter lacking the control routes is only an availability check.

## Inspection and measurement

On the clean starter, 11 of 13 offline `cohesive explain` lookups produced fresh answers. Recheck `partner`, the four processes it names, `partner-reservation/{admit,expire,recover}` and `partner-inventory/requests/{reserve,replace,recover}` with each suffix separately. The two process edges to `partner-recovery/propose` and `partner-recovery/approve` were visible but direct lookup of those transitions returned unknown. Request contracts omit worker bindings. Count these gaps separately from author mistakes. A transaction declaration alone cannot prove runtime ordering.

For a development comparison, run four fresh GPT 6.2 Sol sessions in two pairs, first without then with the CLI, then reverse the order. Both get identical source, guide, packages, export and task. Vary only the installed reader. Keep 60,000 uncached input plus output tokens or 45 minutes per session. Freeze the fixtures, grader and order before launch. Keep failed and truncated sessions.

Report passed, failed and blocked checks separately. Score the handoff independently against the five rows above. Credit a row only if the cited code supports the grant, the decision and its partner consequence, including any retained identity. Give no credit for simply naming a tool. Record observed tool attempts, fresh answers before edits, unresolved lookups, files read and changed, shell bytes and token charges. Compare by assigned access even if nobody invokes the tool. This is a single development task and cannot establish a general advantage.

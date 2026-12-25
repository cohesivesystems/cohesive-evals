# Order history and external integrations

[Task graph](TASK-GRAPH.md#planned-history-and-integration-branches) · [Cumulative study](https://github.com/cohesivesystems/cohesive-evals/issues/327)

Give authors only the current product request and inherited contracts. Each row inherits the preceding row in its branch, starting at the checkpoint named below. Carry forward each arm’s own data, pending work and earlier checks. Freeze synthetic inputs, deadlines and independent expected results before authoring. The checks below are for benchmark maintainers.

## A · Audit history

Start from v1 `remainder` with a partially shipped order. [A1 qualification and SDK audit](../tasks/audit-history/README.md) · [#401](https://github.com/cohesivesystems/cohesive-evals/issues/401).

| Step | Product request | Independent check |
|---|---|---|
| A1 | Show a readable order timeline with the previous and new values of changed fields. | Start with three held units and no allowance. Grant two, ship one and cancel two. Compare summaries and visible fields to the recorded balances. Omit sensitive values, rejected edits, no-ops and rollbacks. A retry adds no entry. |
| A2 | Show who performed each change, through which operation and from which source. | Use two authenticated operators and an automated client. Spoof the actor in input. Check attribution and group the order and stock edits from one cancellation. |

[A2 qualification](../tasks/audit-attribution/README.md) · [#435](https://github.com/cohesivesystems/cohesive-evals/issues/435). Preserve a real edit from the earlier application without inventing an actor. Label the opening state of an existing order explicitly.

## H · Historical recovery and event sourcing

Start from [A2](../tasks/audit-attribution/README.md). [H1 qualification](../tasks/historical-balance/README.md) · [SDK capabilities](../tasks/historical-balance/SDK-AUDIT.md) · [#402](https://github.com/cohesivesystems/cohesive-evals/issues/402).

| Step | Product request | Independent check |
|---|---|---|
| H1 | Show order state at a selected revision. | Compare held, released, shipped and cancelled quantities to a ledger captured at each revision. Distinguish an unknown revision from the latest one. |
| H2 | Recover orders after losing current order rows. | Remove only the agreed disposable rows in a fixture copy. Rebuild twice and compare current state, balances and retry results. No new stock credits or external calls. |
| [H3](../tasks/daily-shipped-units/README.md) | Add a daily shipped-units report covering earlier revisions. | Compare a clean rebuild with incremental updates across a day boundary, including a shipment during rebuild. |
| [H4](../tasks/hold-reasons/README.md) | Add a reason to future holds while keeping old history readable. | Mix revisions from before and after the upgrade. Preserve an unknown reason for old holds and recover the same report. |
| [H5](../tasks/historical-preview/README.md) | Preview an alternative release and shipment from a past revision. | Compare against a disposable fork. Assert zero live writes, audit entries or outgoing calls from the preview. |

At [H2](../tasks/order-recovery/README.md) ([#446](https://github.com/cohesivesystems/cohesive-evals/issues/446)), first allow any design that meets recovery requirements. For a separate practice comparison, restore the same H1 checkpoint and require an ordered event stream to be authoritative. Test reconstruction from that stream with current rows absent. Record whether entries carry state replacements, patches or business events. Keep workload and product checks fixed. A redacted timeline alone cannot establish recoverability.

[Stream authority follow-up](../tasks/order-recovery/events/README.md) · [#457](https://github.com/cohesivesystems/cohesive-evals/issues/457). Keep shipping reads available during repair. Hold the current order and public timeline fixed and vary only the shipment event to verify which source determines the answer.

## I · Partner ingestion

Start from A2, independently of H1. [First qualification PR scope](https://github.com/cohesivesystems/cohesive-evals/issues/403). This source supplies orders and amendments. The v1 historical import supplies picking data.

| Step | Product request | Independent check |
|---|---|---|
| [I1](../tasks/partner-orders/README.md) | Accept orders from a partner and identify their origin. | Lose an acknowledgement and resend. Check one order, one inventory effect and one attribution. Reject conflicting content at the same source revision. |
| [I2](../tasks/partner-updates/README.md) | Retrieve new and amended orders periodically. | Serve overlapping pages with equal timestamps and a stale revision. Verify every expected order and its latest accepted revision. |
| [I3](../tasks/partner-backfill/README.md) | Import older orders while continuing live updates. | Amend a record during backfill. Observe live progress and verify the older copy cannot overwrite it. |
| [I4](../tasks/partner-recovery/README.md) | Resume interrupted imports without gaps or duplicate effects. | Stop before commit and again after commit but before source acknowledgement. Compare source acknowledgements and destination effects to the fixture. |
| [I5](../tasks/partner-formats/README.md) | Accept a second partner’s different protocol and schema. | Give both sources the same external ID. Check independent identity, normalized quantities and progress. |
| [I6](../tasks/partner-corrections/README.md) | Isolate invalid records and reprocess corrected ones. | Mix valid and invalid records, then correct one twice. Require progress for valid neighbors and one successful correction. |
| [I7](../tasks/partner-overrides/README.md) | Preserve manual edits when partner amendments arrive. | An operator overrides the requested ship date. Amend that date and an untouched delivery note together. Preserve the override, apply the other update and explain the skipped change even after display wording changes. |
| [I8](../tasks/partner-coverage/README.md) | Show coverage, lag and unresolved ingestion failures per source. | Pause one source and leave a gap before its latest record. Compare displayed coverage and ages to a controlled clock and source ledger. |

### Field reconciliation

Fork from I7 before I8. Continue through the six rows in order. The [release audit](../tasks/partner-override-release/README.md) covers the upgrade boundary. The [two planning references](../tasks/partner-precedence/README.md) qualify field precedence. The [historical explanations](../tasks/partner-explanations/README.md) trace each field to its source. The [freshness check](../tasks/partner-freshness/README.md) evaluates the same order on both sides of expiry. The [warehouse rollout](../tasks/partner-rollout/README.md) switches individual orders while a live amendment arrives. The [policy preview](../tasks/partner-preview/README.md) compares a proposed rule with two actual approvals on copies of the same roster. Keep an independent record of what each source actually supplied, including equal values and omissions.

| Step | Product request | Independent check |
|---|---|---|
| [I7.1](https://github.com/cohesivesystems/cohesive-evals/issues/502) | Release a manual ship date and restore the latest partner request. | Contrast an omitted date with a matching date. Keep an unresolved legacy promise until confirmed. Retry after a newer override. |
| [I7.2](https://github.com/cohesivesystems/cohesive-evals/issues/503) | Let warehouse planning contribute to the same order. Prefer manual, planning, then partner dates. Prefer partner notes over planning notes. | Reverse arrival order across independent revisions. Withdraw the winning proposal and check fallback without refetching. Isolate unrelated orders. |
| [I7.3](https://github.com/cohesivesystems/cohesive-evals/issues/504) | Explain the winner and alternatives for each field at a given time. | Change the winning source without changing the value. Verify reasons and historical answers after a rename and restart. |
| [I7.4](https://github.com/cohesivesystems/cohesive-evals/issues/505) | Use planning dates only for expedited orders while the dates are fresh. | Change service class and cross the expiry boundary on a controlled clock. A replay cannot refresh a proposal. |
| [I7.5](https://github.com/cohesivesystems/cohesive-evals/issues/506) | Apply a new source preference to existing orders in one warehouse. | Amend an order during rollout, interrupt and resume. Check winners, unaffected orders, old explanations and a second run. |
| [I7.6](https://github.com/cohesivesystems/cohesive-evals/issues/507) | Preview the next policy change before approving it. | Compare exact changes and reasons with an independent calculation and a rollout on a copy at the same cutoff. Check for live writes and external calls. |

## P · Provider selection and execution

Start from v1 `partner-reservation` with an unresolved request. [First qualification PR scope](https://github.com/cohesivesystems/cohesive-evals/issues/404).

| Step | Product request | Independent check |
|---|---|---|
| [P1](../tasks/provider-routing/README.md) | Route new reservations by warehouse. | Lose a committed reply, change the route and restart. Resolve the original provider’s reference and use the new provider for the next request. |
| [P2](../tasks/provider-routing/preferences/README.md) | Honor customer preferences within permitted warehouse routes. | Give two customers opposite preferences and attempt to select a provider outside the allowed set. |
| [P3](../tasks/provider-routing/capabilities/README.md) | Require one permitted provider to support every requested service. | Exclude an incapable preference, refuse split coverage and recover accepted work after eligibility changes. |
| [P4](../tasks/provider-routing/fallback/README.md) | Fall back safely during an outage. | Allow a second provider after definitive non-acceptance. A timeout after a possible commit must reconcile first. Inspect both providers’ attempts and reservations. |
| [P5](../tasks/provider-routing/quotes/README.md) | Compare concurrent quotes before reserving. | Reverse reply order and include a late quote. Check the winning eligible price under a fixed deadline and tie rule. Require a permanent refusal before contacting the next ranked provider for a reservation. Recover the winner without new quotes. |
| P6 | Respect provider quotas, concurrent request limits and spend caps. | Use a burst and controlled clock. Measure peak in-flight calls, accepted costs and progress at an unaffected provider. |
| P7 | Explain why each candidate was chosen or excluded. | Change policy after execution. Compare the original explanation with recorded eligibility, prices, limits and outcomes. |

## W · Webhook publication

Start from v1 `remainder`. [First qualification PR scope](https://github.com/cohesivesystems/cohesive-evals/issues/405).

| Step | Product request | Independent check |
|---|---|---|
| W1 | Notify a customer of each committed shipment. | Repeat equal-sized shipments, lose a reply and restart. Count distinct event IDs separately from attempts. Reject phantom notifications after rejection or rollback. |
| W2 | Let customers subscribe to selected event types. | Mix shipments and cancellations for two customers. Check the exact authorized recipients of each event. |
| W3 | Sign payloads with subscriber-specific credentials. | Verify the received bytes with the intended key. Check rotation, tampering and cross-subscriber isolation. |
| W4 | Retry unavailable subscribers independently. | Stall one receiver and restart. Healthy subscribers and fulfillment must progress while the missing deliveries recover. |
| W5 | Preserve order for each order and subscriber. | Delay the first acknowledgement. Check first successful delivery order while unrelated orders continue. |
| W6 | Show attempts and allow targeted redelivery. | Redeliver one event to one destination. Preserve event identity, record a new attempt and leave other receivers untouched. |
| W7 | Support two payload versions during an upgrade. | Send the same business event to subscribers on different versions and check each against its pinned contract. |
| W8 | Allow filters on business facts. | Change order state between shipment and delivery. Evaluate filters against the event-time facts. |
| W9 | Replay an authorized historical interval to a new subscriber. | Overlap replay with live shipments. Verify complete coverage at the boundary, stable identities and no extra sends to existing subscribers. |
| [W10](../tasks/webhook-publication/rebuild/task.md) | Refresh the internal shipment register without notifying customers. | Include a shipment hidden by every active filter. Check silence, stable histories and snapshot survival, then witness its identity through authorized enrollment. |

## Combined follow-up

[C1 · Preserve the warehouse assignment](../tasks/combined-amendment/README.md)
starts a continuous application path at the I8 handoff. A mixed amendment
requests a new warehouse and date, reduces the quantity and changes a note.
Verify the two independent override decisions after another edit, restart
and replay. No external reservation or notification is due yet.

[C2 · Explain and preview a blocked assignment](../tasks/combined-amendment/preview/README.md)
continues each C1 application. Keep the past decision distinct from the
current warehouse and compare each forecast with an actual assignment on
a disposable copy. Check for writes, extra partner calls and changes in
inventory or order history.

[C3 · Preview provider and recipient selection](../tasks/combined-amendment/impact/README.md)
extends the same console review. Calculate the first provider that could
handle the whole order and the subscriptions that would receive a move.
Test policy changes on restart and verify that the preview leaves the database
and external services untouched. It predicts a route before live admission.

[C4 · Deliver warehouse-change notifications](../tasks/combined-amendment/impact/delivery/task.md)
takes each application's C3 database forward on separate restores. Recheck the
forecast, execute the assignment and observe actual HTTP delivery. Change
subscription filters while recovering a lost reply. Preserve acknowledged
recipients, reject ineligible moves and keep owner-only and rolled-back edits
silent. Provider selection gates assignment. No external reservation runs here.

[C5 · Transfer the reservation after a warehouse move](../tasks/combined-amendment/impact/delivery/transfer/task.md)
adds an independent stock provider to the C4 assignment. Reserve the replacement
before releasing the original unit. If release refuses, undo the replacement.
Verify the same move identity and original provider through a lost reply at
each step, even after changing routing preferences. The assignment and
customer notification remain committed. Qualify one unsettled move per order.

[C6 · Stop a pending transfer](../tasks/combined-amendment/impact/delivery/transfer/withdrawal/task.md)
lets an operator cancel one visible transfer before release. Recover the
actual reservation outcome and undo only a confirmed replacement. Preserve
the original hold, assignment and notifications across restart. Reject a
competing move while pending and a withdrawal after release or normal
compensation has started.

[C7 · Protect a move before transfer admission](../tasks/combined-amendment/impact/delivery/transfer/withdrawal/admission/task.md)
starts at the assignment commit. Reject a competing warehouse change even
when the stock worker has not started the new transfer, or a prior successful
one remains visible. Retain this protection on restart. Once the reservation
has moved, let a later assignment proceed under the current routing policy.

The broader integration scenario still requires authorized inspection through MCP.
Before relying on the full provider and webhook guarantees, carry the same
application and committed data forward, add the single-provider contract from v1 and recheck P1–P7 and
W1–W10 in order. C4 qualifies a subset of notification behavior. Do not
splice together independently authored checkpoints. Verify that preview
leaves orders, reservations and deliveries unchanged, rebuilding internal
state stays silent and only explicit replay sends historical notifications.

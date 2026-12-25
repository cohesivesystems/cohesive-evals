# Acceptance obligations

These are reviewer-facing examples for the [change requests](requirements.md). The grader should vary IDs, order and page boundaries. Compare complete persisted documents and affected-root sets derived independently from source facts. Check the old and new owners even if a full rebuild would hide a stale incremental result. A correct final document alone cannot establish bounded work or atomic recovery.

## Inherited behavior at every stage

Replay the [eleven stage 7 checks](../qualify.py) and the [three extended cases](../authors/Holdout.cs.txt) against the current contract. Extend fixtures with neutral defaults. At stage 13, attach existing notes to shipments and replace direct note ownership assertions with shipment-based expectations. Keep the original archives unchanged. At stage 14, run the full suite on Search and the applicable page, stop, facility, customer and recovery checks independently on RouteSearch.

| ID | Evidence required for each stage |
|---|---|
| EV-BASE-1 | After backfill, every expected document survives a restart without source access. Compare every field, order, null and empty array. A missing root returns null. Before publication reads and deliveries fail as in stages 1 and 3. |
| EV-BASE-2 | Apply inserts, changes and deletions on each added path across a root page boundary. Inspect root reads and committed writes for missing, unrelated and duplicate roots. Restart before a leaf event. Repeat delivery and deliver an older edit after a newer one. Persist current values throughout. |
| EV-BASE-3 | Observe bounded source requests and key sets, including empty batches. Where reachable, accept 100 matches and reject 101 with the source row limit error. For aliases, 100 distinct active visits can request at most 100 unique matches. Check that unrelated aliases cannot cause overflow. Preserve completed pages, roll back the failed page and leave the prior publication readable. |
| EV-BASE-4 | Fail storage on a later backfill page. Reopen, resume after the last committed root and publish a complete replacement. Verify removed roots and obsolete dependency paths stay gone. Fail a later incremental write, require the original database error and zero partial changes, then retry successfully. |

## 8 · Customer reference

| ID | Exercise | Expected observation |
|---|---|---|
| EV-08-1 | Use a missing customer, a null reference, an empty value and a padded value. | Results are null, null, empty and the exact padded string. Load references and customer names are unchanged. |
| EV-08-2 | Share a customer across pages. Change only its reference, detach one load, delete and recreate the customer. | Each edit reaches the current consumers once. The detached load follows its new customer. The reference comes from the existing customer read. |

## 9 · Account manager

| ID | Exercise | Expected observation |
|---|---|---|
| EV-09-1 | Start with no customer, no manager key and an unresolved manager key. Insert the missing manager, then add the missing customer with that manager. | Names appear only when the complete path exists. Missing managers never suppress customer fields. |
| EV-09-2 | Two customers share a manager. Reassign one, then rename, delete and recreate the old manager. | The reassigned customer's loads follow the new manager. The old manager reaches just the remaining customer's loads across pages. |

## 10 · Customer facility names

| ID | Exercise | Expected observation |
|---|---|---|
| EV-10-1 | Request (A,X) and (B,Y). Seed misleading aliases for (A,Y) and (B,X), plus an empty alias for (A,X). Repeat X on a load. | Only requested pairs are read. Both X visits show the empty alias. B sees Y's base name. |
| EV-10-2 | Insert an alias before the customer or facility exists. Add the customer and facility in both orders. Remove each in turn. | Missing facility gives null. Missing customer with a present facility gives the base name. Both present give the alias. |
| EV-10-3 | Rename a masked facility, move an alias to another customer and facility, then delete it. | The masked name stays fixed until the move. The old pair reveals the latest base name. Only old and new pair consumers refresh on the move. Deletion restores fallback. |

## 11 · Additional equipment

| ID | Exercise | Expected observation |
|---|---|---|
| EV-11-1 | Insert assignments out of order, two for the primary unit and one for missing equipment. Include a load without assignments. | Every assignment appears once in ID order. Missing data leaves a null type. The original primary field and empty arrays survive. |
| EV-11-2 | Add missing equipment before its type. Share that type through primary and additional paths. Rename it, remove one path and rename again. | All visible paths converge. Each affected load refreshes once and remains reachable until its last path disappears. |
| EV-11-3 | Move an assignment while switching equipment, then change the old and new equipment independently. | Both owners update on the move. Later changes follow only remaining paths. The combined lookup reads shared keys once and enforces the per-source limit. |

## 12 · Cancelled stops

| ID | Exercise | Expected observation |
|---|---|---|
| EV-12-1 | Mix 100 active stops with extra cancelled stops, tied sequences and a facility used only by hidden stops. Activate one more. | The first page succeeds in order without reading hidden-only lookups. The extra active stop causes overflow without a partial update. |
| EV-12-2 | Cancel one of two visits to X, then cancel the last. Change X and its alias after each cancellation. | The first cancellation retains ownership. After the last, the load has an empty array and neither leaf refreshes it. |
| EV-12-3 | Move a cancelled stop between loads and reactivate it. Also move and cancel an active stop in one edit. | Hidden move touches neither owner. Reactivation reaches only the new owner with current names. Move plus cancellation removes the visit from just the old owner. |

## 13 · Shipment-owned notes

| ID | Exercise | Expected observation |
|---|---|---|
| EV-13-1 | Interleave note IDs across shipments, add an orphan note and a shipment without notes. Insert the missing shipment later. | Notes are globally ordered per load. No sibling multiplies. The orphan appears when its shipment resolves. |
| EV-13-2 | Move a shipment with several notes across loads, then delete and recreate it under another load. Send no note events. | All its notes move, disappear and return with the shipment. Other shipments' notes remain intact. |
| EV-13-3 | Reassign a note across shipments of the same load and then across loads. Rename it after restart. | The first change refreshes one owner and the second both. The rename reaches only the latest owner. The page limit counts notes across shipments. |

## 14 · Route search

| ID | Exercise | Expected observation |
|---|---|---|
| EV-14-1 | Publish route search before main search. Include a load with no active visits. Restart and read each separately. | Each publication uses its host-supplied view name verbatim. Route documents contain exactly the four requested fields. Main remains unpublished until its own build. Both later agree on all shared fields. |
| EV-14-2 | Move a stop, change an alias, rename a customer and cancel a visit. Then change each unrelated source type. | Shared paths converge after both deliveries. Unrelated events cause no route root reads or writes. Route construction reads only its own sources. |
| EV-14-3 | Commit one output and fail the other during a shared change. Restart and retry only the failed output. Repeat in reverse order. | The successful output persists. The failed output remains at its previous state until retry. Both converge without duplicate visits. |
| EV-14-4 | Interrupt a route replacement after a page, replace the main output independently, then resume route publication. | Checkpoints and cutovers remain independent. Neither replacement removes or exposes the other's partial state. |

## Scoring boundary

Record each ID separately with observed and expected facts. Require every applicable check for stage completion. Report unexecuted checks as such, including checks blocked by earlier failures. Keep the inherited check names when reporting regressions. Seed a plausible defect for each new behavior before relying on the grader. Identify storage fault injections separately from mistakes an application author can make.

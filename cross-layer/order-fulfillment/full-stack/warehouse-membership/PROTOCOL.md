# Authorization semantics and qualification plan

Start from [partner access](../partner-access/README.md) with an inherited confirmed order plus new orders. The product scope is the two partner commands, reservation status and the recovery inbox. The membership authority is host-owned. No administration endpoint, login system or new receipt API is in scope.

## What each caller may do

A valid credential identifies a stable local principal. Use the trusted warehouse and its current active membership. For this task the directory is authoritative for permissions. Keep the same credential, including its stale permission claims, throughout a change. A principal can have one active membership per site in these fixtures. A separate site grant cannot supply a missing local capability. Never combine capabilities across sites or identities.

| Caller at the selected site | Reserve or expire, including retry | Read status or inbox |
|---|---|---|
| Invalid or missing credential | 401 | 401 |
| Authenticated, authority unavailable | 503 | 503 |
| Revoked, absent, inactive, wrong site or no grant | 403 | 403 |
| Write only | Existing command result | 403 |
| Read only | 403 | Existing read result |
| Read and write | Existing command result | Existing read result |

Denials have empty bodies. Invalid credentials take precedence over a directory outage. A complete lookup establishing no grant produces 403. An inconclusive lookup, including conflicting authority records, produces 503. Headers, request fields and old grants cannot override either decision. A failed permission check cannot create, redispatch, update or disclose work.

**Receipt** here means the partner confirmation visible in the existing status projection. The command response is an empty 202. There is no separate receipt URL or public provider key. A current writer may retry another writer's identical intent for the same order and receive 202. A changed SKU or quantity returns 409. Obsolete and repeated expiry notices for an existing order return 202 without new work. These decisions all require write. A matching request never restores access to the status or the review list.

## Order of decisions

1. **Membership change** takes effect at the authoritative commit. A completed change must be visible on every serving instance. No grace period for cached grants.
2. **New durable work** is accepted when the reservation intent or replacement obligation commits locally. If removal commits first, the old permission cannot authorize that commit. An earlier check at request arrival is insufficient. If admission commits first, a dropped or delayed HTTP response cannot undo it.
3. **Reads and no-op replies** must correspond to one point during the request when both permission and the returned state were valid. In particular a read admitted before removal cannot disclose a reference first recorded after removal. Previously delivered information cannot be recalled.
4. **Delivery** continues from the committed intent with a workload identity. Preserve order, quantity, provider key and the particular expired reference. Permit reconciliation, retry and recording success or no-stock. A later expiry of a different reference requires a new authorized command. Keep who requested the work distinct from who attempted delivery. Do not forward a user's credential.

Ordinary duplicate transport is permitted under the inherited provider contract. Check one business commitment per intent, separately from attempt count. A membership outage blocks new user decisions. Previously committed work can proceed while the delivery service's own authority and its dependencies remain available.

## Independent checks to implement

The controller owns membership changes, completion barriers and provider observations. Keep the expected results independent of the application's policy model. Run each scenario from a clean fixture. Before removal, prove the same principal can perform both a write and a read. Keep an independent writer and reviewer active at the local site and a separate membership for the lead at a second site. Use the same order ID at both sites with distinct references to make cross-site disclosure observable. Retain the [reservation](../partner-reservation/task.md), [expiry](../expiry/task.md) and [access](../partner-access/PROTOCOL.md) checks.

| Scenario | Controlled sequence | Required observation |
|---|---|---|
| Current permissions | Warm two hosts with one lead credential. Downgrade to read, revoke locally, then issue a fresh read-only membership. | Both hosts change immediately. The other site remains usable and never returns the local reference. Restart cannot restore removed powers. |
| Denied calls | Repeat identical and conflicting reserves, current and stale notices, invalid bodies, unknown IDs, empty and populated reads. | Empty 403 in every denied case. No new intent or partner attempt. An independent authorized caller observes unchanged state. |
| Authority outage | Warm a positive decision, make the directory unavailable, retry, revoke during outage, restore service. | 503 for authenticated callers, 401 for anonymous, then 403 for the revoked user. No fallback to the prior grant. |
| Removal wins | Pause before admission can commit, complete removal, then resume. | 403 and no work. If admission excludes the change, establish actual commit order and test removal first separately. |
| Admission wins | Hold delivery after local commit. Lose the caller response, revoke, restart and allow dispatch. | Original caller's retry is denied. An independent writer gets 202 on exact replay. One reservation completes with the same key. |
| Lost partner reply | Withhold the replacement response after provider commit. Revoke and restart before local receipt recording. | Worker recovers the same reference once. A current reader sees revision N+1 and the former member receives 403. |
| Review incident | Accept an expiry before removal. Release a terminal no-stock response afterwards. | Exactly one incident and one revision increment. Only current readers can see either. |
| Read race | Pause a read, revoke access, then finish the replacement before the read resumes. | Earlier authorized snapshot or denial. Never disclose the new reference to the removed member. |

For the admission-wins case, distinguish losing the client's 202 from losing a provider reply. Verify the pending local intent independently before revoking access. After restart, withhold every new caller request until the controller observes the worker recover. This prevents an authorized resubmission from masking a dropped obligation. Exercise a new expiry of the replacement under both the removed and the independent writer.

Keep a private decision trace for the race checks with actor, site, operation, membership revision or equivalent ordering evidence, intent identity and executing workload. Compare against controller barriers and the independent provider ledger. A timeout alone proves neither denial nor commit order. Report unsupported coordination, setup and build failures separately from behavioral mismatches. Preserve the inherited five-second recovery window once the app and provider are available.

See the [live qualification](QUALIFICATION.md) and the [starting SDK audit](README.md).

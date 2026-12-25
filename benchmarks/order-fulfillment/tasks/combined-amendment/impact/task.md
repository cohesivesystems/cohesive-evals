# C3 · Preview the downstream impact of a blocked warehouse amendment

Before accepting the request, a console operator needs to know which provider
would receive the first reservation and which customers would be notified.
Use the current order and today's trusted configuration. Never reserve, send,
queue work, allocate a key or contact a provider to make a prediction.

Continue each [C2](../preview/task.md) application at revision 9. Reuse its
separate revision 10 fork for owner-only edits and a second destination.
Keep C2's endpoint intact. GET the sibling
`/orders/{id}/warehouse/decisions/{revision}/impact` under the same access
rules. Return 200 with exactly these members.

* `preview` is the complete C2 response, including the original explanation,
  current assignment and proposed assignment. Ignore query and identity hints.
* `status` is `Ready`, `NoProvider` or `NoMove`. Only an actual change of
  warehouse would trigger a first external reservation and warehouse-change
  event. A transfer of ownership alone has no downstream effect.
* `candidates` lists the proposed warehouse's permitted providers in
  configured order, each with `provider` and ordinally sorted distinct
  `missing` services. One provider must meet every requirement. Choose
  the eligible preference, otherwise the first eligible provider. Report
  all candidates even when none can handle the order. NoMove has none.
* `reservation` is null unless Ready, then an object with `provider`,
  `warehouse` and the current outstanding `quantity`. Ignore the original
  intake quantity. NoProvider blocks approval, including notification.
* `recipients` lists subscription IDs in ordinal order only when Ready.
  Match a granted partner and an enabled warehouse-change subscription.
  Optional `from` and `to` filters must both match the proposed event.
  A null filter is unrestricted. Never return credentials, URLs or
  excluded subscribers. A ready route can have zero recipients.

The fixture supplies validated JSON via `AMENDMENT_POLICY` at startup.
[The fixture](impact_checks.py) supplies unique names, routes in priority
order, provider capabilities, a preference and requirements per partner,
and subscriber grants and filters. The only allowed network endpoints for
future effects are the local canaries under `baseUrl`.

## Qualification boundary

Check each arm on its own two sealed C2 snapshots. Start with the base
policy, replace policy at restart, then restore the base. Include a preferred
provider missing one service, a capable preference, split coverage, a
preference outside the route, filtered grants and a ready order with no
subscribers. Compare exact JSON with enumerated answers independent of the
implementations. Recheck C2 against its recorded disposable assignments.

Observe committed application state, row versions, sequences, both upstream
feeds and a reachable provider/webhook witness. Require no additional calls,
including failed attempts. Recheck authorization on absent resources,
historical decisions, balances, coverage, the old preview and restart.
Challenge the checks with incorrect selection, excess recipients, an
owner-only send plan, a hidden write and a network probe.

This is a plan for a first request at a settled boundary. Live admission,
quotes, quotas, retries, outbox publication and delivery guarantees require
later qualification on the same path. The effects here are predictions.

# P1 · Route new reservations without moving accepted work

[Issue #404](https://github.com/cohesivesystems/cohesive-evals/issues/404) · [Product request](task.md) · [SDK audit](SDK-AUDIT.md) · [Independent checks](qualify_routing.py)

An idempotency key is meaningful within a provider. If North committed
a reservation but the response never arrived, retrying at South can
create a second reservation under the same key. A 404 from South tells
us nothing about what North did.

## Starting point

Use the v1 [partner reservation](../partner-reservation/README.md)
applications before payment. The next dispatch supplies a complete
source manifest, database, search snapshot and North ledger for each
arm. Use the conventional submission and the qualified Cohesive repair
on the original `4709a416` SDK. The later [I8 SDK](SDK-AUDIT.md) is
audited separately. This is a branch from v1. There are no imported I8
orders, reconciliation changes, payment code or new author sessions.

Start the original application, verify the one completed reservation
and race four identical submissions for a second order. North commits
and loses the reply. Verify Pending, replay and conflict, kill the
process, then freeze the database and North ledger. South starts empty.
The original warehouse search snapshot remains the source of the
unchanged pages. Restore the same saved inputs separately for the
reference and each control. The [migration](routing.sql) runs twice.

## Schedule and expected facts

| Stage | Host | Expected provider | Observation |
|---|---|---|---|
| Cold upgrade | A now uses South | North | Recover the lost v1 reference and preserve the completed reference. |
| New request | A | South | Commit at South, lose the response and kill the host while Pending. |
| Reverse the routes | A now uses North | South | Reconcile the second lost reply with South's original key. |
| New request | A | North | Use the new assignment for a distinct order. |
| Same configuration, new request | B | South | Use B's assignment and replay all five orders from B. |

Both hosts run in succession on the same database. The case tests
restart boundaries. It does not model a live configuration change in
the middle of admission. Provider endpoints remain fixed.

Every recovery must return the exact provider reference at revision one.
The grader reads both private SQLite ledgers and logs each attempted
lookup and submission before provider deduplication. Repeated attempts
at the original provider are permitted. It also compares inventory,
reviews, picking page contents and physical document versions. The
attempt counts cover P1 only. The commitment totals include v1.

## Implementation

| Responsibility | [Conventional](conventional.patch) | [Cohesive](cohesive.patch) |
|---|---|---|
| New work | [Host configuration](ReservationRoute.cs) selects the warehouse default. | Same host contract. |
| Admission | The insert stores provider and key together. On conflict it only compares the intent. | The same insert follows the existing backend order lookup. |
| Worker | Select the named client using the saved provider. Keep the existing explicit lookup and conditional POST. | Bind the declared Request once per provider. Select the saved binding and call `ExecuteAsync`. |
| Completion | Retain the first reference in the original store. | Same store and worker pattern. |

The SDK supplies the lookup and retry protocol for the typed request.
Both applications still own the routing decision, recording it with
admission and resolving the correct client after a restart. This case
does not establish a performance or authoring advantage.

## Reproduce

Use Python 3.11, Docker and the [driver](../driver/) images. Set
`parents` to a directory containing the two qualified v1 application
roots named `conventional` and `cohesive`. Each includes its offline
packages. The runner checks every file against the corresponding
[pre-payment checkpoint](../payment/evidence/) before building.
Use a fresh output directory. From the repository root run

```sh
export PYTHONPATH="$PWD"
task=benchmarks/order-fulfillment/tasks/provider-routing
for arm in conventional cohesive
do
    python3.11 "$task/qualify_routing.py" "$arm" "$parents/$arm" "$scratch/p1-$arm"
done
python3.11 -m unittest discover -s "$task"
```

Each run creates fresh order IDs, provider keys and references. Compare
the named outcomes and routing evidence. The file digests identify one
specific run. No raw key or provider reference is needed in the
published results.

## Qualification results

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

| Observation | Conventional | Cohesive |
|---|---|---|
| Lost references recovered | North, then South | North, then South |
| New destinations | South, North, South | South, North, South |
| Final commitments | North 3, South 2 | North 3, South 2 |
| Inherited reviews | 3 | 3 |

Two deliberately broken implementations exercise distinct errors in each
arm. The first resolves pending work using the current host default. The
attempt log catches the inherited key reaching South. The second always
chooses North for fresh work. North's ledger reaches three reservations
when it should still have two. A separate unit test rejects even a
foreign GET that causes no commitment.

An earlier version of the second control left an unused constructor
argument, which failed compilation under warnings-as-errors. It received
no behavioral credit. The corrected control changes the assigned provider
at configuration time. Both final runs start from the unmodified v1
applications and restore fresh copies of each pending checkpoint.

## Follow-up SDK replay

The [separate provider-binding replay](replay/README.md) uses the same
saved Cohesive handoff with a new SDK. It replaces the reservation store
and polling service with generic entity creation, a pinned destination
and a receipt transition. The table above describes the original run.

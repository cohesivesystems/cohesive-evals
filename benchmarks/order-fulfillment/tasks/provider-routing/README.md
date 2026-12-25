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

## Three implementations

The [Alchemy reference](alchemy/README.md) evolves a native Domain application through
reassignment, single-provider reservation and P1. The two C# applications retain their
original inputs. The Cohesive column below uses the [SDK replay](replay/README.md).
All three passed the same P1 schedule and detected both wrong-provider controls.

| Responsibility | Conventional C# | Native Alchemy | Cohesive C# |
| --- | --- | --- | --- |
| Admit once | Npgsql insert from orders, unique order key, compare after conflict | Order lookup, ID index and serialized Domain command. Only the first request emits an event | Order lookup, repository create-if-absent and comparison on conflict |
| Keep the original route | Persist provider and key in separate columns | Include provider and key in the accepted event and aggregate state | Pin provider, connection and key as one delivery identity |
| Read pre-upgrade work | Migrate old rows to North | Decode missing provider as North | Migrate old keys to the North account while preserving the wire key |
| Recover | Poll pending rows and issue GET then POST on a miss | Policy invokes ExternalSystem. Startup checks indexed IDs and reuses settlement and HTTP code | DeliverFrom derives work from the receipt transition. RequestProviders selects the retained account |
| Record confirmation | UPDATE only an outstanding key | Confirm checks the key, tolerates the same receipt and rejects replacement | Transition guard and SDK claim, version and receipt checks |
| Additional model checks | Shared external oracle | Domain Story exercises replay, conflict and stale confirmation | [Offline effect probe](replay/model/README.md) checks eligibility, request projection, confirmation and retention |

The C# conventional change is a small extension of an existing worker. Alchemy makes the
first acceptance an explicit domain event. Cohesive reuses its confirmation rule in the
worker and in offline inspection. The three applications still own order existence,
the meaning of an identical request and their HTTP surfaces.

## Follow-up experiments

1. [Atomic admission and declarative binding](atomic/README.md) moves the Cohesive
   admission decision into a Process and projects POST and GET from a service.
   It reuses the SDK replay's checked source and pending handoff.
2. [Cancellation versus admission](race/README.md) introduces a new requirement
   across all three references. Each unmodified predecessor serves as a negative
   control. Each successor must still pass all P1 checks.
3. [Compensating cancellation](compensation/README.md) adds a partner release
   operation. A shopper can now cancel after admission. Recover both lost
   responses and return stock to the original provider.

## Next evolution

[P2](preferences/README.md) applies customer preferences only within permitted
warehouse routes and preserves the original destination through recovery and
cancellation. It starts from the latest qualified reference in each condition.

# Compensating an accepted partner reservation

[Shopper request](task.md) · [Independent grader](verify_compensation.py) · [Partner](release_provider.py) · [Runner](qualify_compensation.py)

The [previous step](../race/README.md) refused cancellation after admission
because a vendor could hold stock indefinitely. The new vendor operation
returns it. This is a **new business command** against durable work. The
original HTTP command and its transaction have already completed, sometimes
in a previous version of the application. A rollback handler scoped to that
original invocation would no longer be running.

## What changes

| Responsibility | [Conventional](conventional.patch) | [Cohesive](cohesive.patch) | [Alchemy](alchemy.patch) |
|---|---|---|---|
| Commit the local decision | Apply the existing order machine under the order lock. Update the reservation flag in that transaction. | The atomic cancellation Process reads both entities, handles the existing machine rejection and requests release with a second transition. | One Domain decision records StatusChanged and ReleaseRequested across Shipment and Reservation. |
| Wait for the original receipt | Select outstanding rows. A missing reference sends the worker through its existing reserve path. | The confirmation transition stays eligible until it has a reference. The release transition requires the flag, the original receipt and no release receipt. | A policy listens for Requested and ReleaseRequested. Recheck aggregate state after confirmation to catch a concurrent cancellation. |
| Return stock | Extend the client, request payload and fenced completion update for releases. | Declare the second request and bind both effects to the same DeliverFrom worker. It supplies claiming, retry, lookup, submission and guarded receipt recording. | Extend the external system and shared delivery function. RecordRelease checks the key and original reference before retaining the receipt. |
| Recover | The worker scans pending rows after restart. | The persisted entity, identity pin and SDK lease survive replacement. | The policy has an inherited 60-second lease. A startup sweep uses an ID index. A revision fence prevents an old sweep from dropping a newer command's recovery marker. |

Each implementation uses the original key within separate reserve and release
namespaces on the original account. HTTP runs outside the local transaction.
An unresolved reservation is reconciled even when the shopper has cancelled.
The provider can therefore accept stock and then immediately return it.

Cohesive keeps the admission and status service from the prior step. Registering
the cancellation operation with both Ok and Accepted failed during development.
The pinned SDK permits one success kind per subject operation. The reference
uses PrepareAtomic and MapAtomicPost for this operation and declares its
metadata, identity grant, resource ownership check and response rules explicitly.
The remaining duplication is a candidate for mixed-success support in Subjects.
The two HTTP request bindings also repeat the account list.

## Evidence

The [conventional](conventional-results.json), [Cohesive](cohesive-results.json)
and [Alchemy](alchemy-results.json) reports identify the exact race trees,
patches and original v1 handoffs. Each control must return the previous
409 OrderNotCancellable on a confirmed draft and leave it Draft. A build
or infrastructure error cannot qualify that control.

Each patched reference runs P1 on a fresh restore with the migration applied
twice. The additional phase forces the following histories.

1. Cancel an empty draft first. Its reservation must remain absent.
2. Cancel a confirmed legacy North reservation while North cannot release.
   Race four cancellation retries and deny submission while the return is pending.
3. Lose the reply to a South reservation and cancel before the receipt arrives.
   No release may be attempted yet. Kill the application and change the route.
4. Restore both accounts. North returns its stock. South confirms the original
   hold, commits its release and drops the reply. Check that the application
   still reports Releasing. Kill again and require the exact opaque South receipt
   after recovery, before sending another command.
5. Keep a submitted order's reservation intact, exercise the binary SKU boundary,
   race eight fresh pairs and restart at the other site. Compare both ledgers,
   attempts, closed and unrelated receipts, inventory, reviews and page versions.

One reservation and one release per compensated order are provider commitments.
Retries can produce more HTTP attempts. The two forced returns plus the number
of admission-first races explain each report's release counts. Race schedules
vary. This checks selected histories on a single application host. It cannot
establish crash safety at every instruction, concurrent host safety, latency or
relative authoring effort. No new model sessions or SDK changes were used.

The Alchemy image also runs its tests, including the updated two-aggregate
Story. The [Cohesive offline probe](Inspect.cs) exposes both registered effects
in a disposable copy. For each provider it checks five states against an
independent eligibility table, applies a late confirmation and a release through
OfflineTransition, and checks the returned key, payload and receipt retention.
Those extra checks are separate from the common grade.

## Reproduction

Start at the repository root with the [race work directories](../race/README.md)
and the corresponding original cold handoffs. Use a fresh output directory
for each run. The archives are local synthetic inputs. Regenerating them with
new random identifiers would require a new chain of fingerprints.

```sh
p=benchmarks/order-fulfillment/tasks/provider-routing
export PYTHONPATH="$PWD"
python3.11 "$p/compensation/qualify_compensation.py" conventional \
  "$scratch/race-conventional/work" "$scratch/p1-conventional" "$scratch/return-conventional"
python3.11 "$p/compensation/qualify_compensation.py" cohesive \
  "$scratch/race-cohesive/work" "$scratch/p1-cohesive" "$scratch/return-cohesive"
python3.11 "$p/compensation/qualify_compensation.py" alchemy \
  "$scratch/race-alchemy/work" "$temp/run/routing" "$scratch/return-alchemy"
python3.11 "$p/compensation/inspect_effects.py" "$scratch/return-cohesive"
python3.11 -m unittest discover -s "$p"
```

## Follow-up on mixed responses

The [Subjects replay](subjects/README.md) preserves this reference and its
qualification. On SDK ec0fd873 the cancellation service can directly declare
both 200 and 202. The replay uses the same task, cold handoff and grader.

## Follow-up on delayed Alchemy delivery

The [Alchemy recovery replay](alchemy-recovery/README.md) reproduces the
five-second miss with a recently interrupted inbox and qualifies a separate
repair on both a held lease and the unmodified handoff. The original miss
and successful repeat remain recorded.

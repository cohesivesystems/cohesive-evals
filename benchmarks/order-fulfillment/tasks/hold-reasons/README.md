# H4 · Hold reasons across an event schema change

[Request](task.md) · [#479](https://github.com/cohesivesystems/cohesive-evals/issues/479) · [Conventional results](conventional-results.json) · [Cohesive results](cohesive-results.json)

The original [H3](../daily-shipped-units/README.md) host reads a shipment made before
reporting, then releases and re-holds the same order without a reason. Stop that host,
dump the database and install H4. The new host sees a real mix of old and new events.
The exercise assumes a cutover with one active writer version.

## What changed

| | Conventional | Cohesive |
|---|---|---|
| Place a hold | [Bind the DTO and set transaction-local metadata](conventional/holds.patch) before the existing Stateless update. | [Bind a reason-only command](cohesive/holds.patch) to a guarded transition. The command and the recorded event share the same state assignments. |
| Retain the reason | [Add optional metadata](conventional/migrate.sql) to the stream. Set the default separately so earlier rows stay untouched. | Record a typed `HoldPlaced` fact for new commands. Existing holds are still field changes. The SDK retains the trusted action ID with the event in the same transaction. |
| Explain a past hold | [SQL](conventional/HoldHistory.cs) finds the last rising edge through the requested revision and joins the action to the stream. | [C#](cohesive/HoldHistory.cs) selects the last change to the hold flag and asks for its typed event. |

The public revision number starts at audit enrollment. Stream positions start later.
The host assigns a unique trusted action ID. Actor and source remain in the protected audit. A reason
belongs to the start of a hold, even if someone reasserts the hold with a different
reason while resetting a partial allowance.

This is an additive evolution from sparse changes to richer events. Neither implementation
rewrites past events or needs an upcaster for two incompatible versions of a named fact.
The reason is part of the retained event. It does not change the order's state shape.

H3 stays on [d2c53226](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-d2c53226).
H4 uses [8fe6feb3](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-8fe6feb3)
from [SDK #1172](https://github.com/cohesivesystems/cohesive/pull/1172).
The [earlier H4 reference](https://github.com/cohesivesystems/cohesive-evals/tree/4d6e48f2/benchmarks/order-fulfillment/tasks/hold-reasons)
carried the ID in both DTOs and searched events for the entire partition. With attributed
audit enabled, the existing event registration only needs the reason.

```csharp
.Record(changes.Hold, (_, input) => new HoldPlaced(input.Reason), changes.Held)
```

The app authorizes the reader and chooses the legacy fallback. The SDK resolves the
audit field alias and looks up the matching fact for that order and action.

```csharp
var snapshot = await history.AtRevisionAsync(FulfillmentStoragePolicy.LocalPartition, id, revision, ct);
if (snapshot is null) return Results.NotFound();
var hold = snapshot.LastChange(order => order.ShippingHold);
if (!hold.After) return Results.Ok(new HoldView(false, null));
var placed = await hold.EventAsync(changes.Held, ct);
return Results.Ok(new HoldView(true, placed?.Payload.Reason ?? "Unknown"));
```

## Independent qualification

[The ledger](hold_checks.py) checks the hold and the original balance at each revision.
The sample order has two shipped units and one unit outstanding after the mixed sequence.

| Revision | Action | Reason in force |
|---|---|---|
| 0–3 | Earlier opening, allowances and shipment | Unknown |
| 4–5 | Old host releases and re-holds | None, then Unknown |
| 6–7 | New host releases, rejects invalid inputs, aborts a hold at commit, then succeeds | None, then Quality |
| 8–10 | Partial allowance, shipment and reassertion | Quality |
| 11–12 | Full release and a new hold | None, then Address |
| 13 | Cancel the remaining unit and retry | None |

[The runner](qualify_holds.py) restores a separate database for each control. It checks
original event contents and row versions, commit rollback with a separate fault witness,
repeated setup, restart, loss of both current rows, two repairs, report rebuild and replay.
Both original H3 shipment schedules run again on the upgraded binaries on separate restores.
An invented historical reason must fail at revision 5. Replacing new reasons with Address
must fail at revision 10. Only the expected incorrect HTTP 200 qualifies each defect.

The first Cohesive development build returned 500 for a null reason. Its typed outcome enum
needed a string converter. The corrected build applies the same convention as release and ship.

A separate trial with direct body binding on the new SDK returned 500 for an explicit
JSON null reason. The nullable request DTO normalizes null to an empty string so the
transition returns the required 400.

## Limits and follow-up

The SDK reads one order's bounded audit timeline (default 1,000 snapshots). The indexed
PostgreSQL lookup reads at most two matching rows to detect ambiguity. A missing fact
can look like a legacy reasonless hold, so both references assume intact history.
Upgrade readers before writing attributed events. This run exercises H3 to H4 only.
It does not cover upgrading the experimental H4 payload, concurrent mixed writers,
throughput or authoring cost.

## Reproduce

Follow [H3](../daily-shipped-units/README.md#reproduce) first. Keep its private outputs,
packages and environment. Use fresh output directories.

```sh
python3.11 "$tasks/hold-reasons/qualify_holds.py" "$scratch/daily-conventional" "$scratch/holds-conventional"
gh release download eval-sdk-8fe6feb3 --repo cohesivesystems/cohesive --dir "$scratch/holds-sdk"
python3.11 "$tasks/hold-reasons/qualify_holds.py" "$scratch/daily-cohesive" "$scratch/holds-cohesive" --sdk "$scratch/holds-sdk"
```

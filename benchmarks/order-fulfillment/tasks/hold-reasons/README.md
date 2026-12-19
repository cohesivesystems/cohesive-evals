# H4 · Hold reasons across an event schema change

[Request](task.md) · [#479](https://github.com/cohesivesystems/cohesive-evals/issues/479) · [Conventional results](conventional-results.json) · [Cohesive results](cohesive-results.json)

The original [H3](../daily-shipped-units/README.md) host reads a shipment made before
reporting, then releases and re-holds the same order without a reason. Stop that host,
dump the database and install H4. The new host sees a real mix of old and new events.
The exercise assumes a cutover with one active writer version.

## What changed

| | Conventional | Cohesive |
|---|---|---|
| Place a hold | [Bind the DTO and set transaction-local metadata](conventional/holds.patch) before the existing Stateless update. | [Bind the DTO and trusted change ID](cohesive/holds.patch) to a guarded transition. The command and the recorded event share the same state assignments. |
| Retain the reason | [Add optional metadata](conventional/migrate.sql) to the stream. Set the default separately so earlier rows stay untouched. | Record a typed `HoldPlaced` fact for new commands. Existing holds are still field changes. Keep the entity state shape, older reducers and the SDK [d2c53226](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-d2c53226) fixed. |
| Explain a past hold | [SQL](conventional/HoldHistory.cs) finds the last rising edge through the requested revision and joins the action to the stream. | [C#](cohesive/HoldHistory.cs) walks visible changes backwards and matches the action to the typed event relation. |

The public revision number starts at audit enrollment. Stream positions start later.
The host supplies the action ID for both records in the same transaction. A reason
belongs to the start of a hold, even if someone reasserts the hold with a different
reason while resetting a partial allowance.

This is an additive evolution from sparse changes to richer events. Neither implementation
rewrites past events or needs an upcaster for two incompatible versions of a named fact.
The reason is part of the retained event. It does not change the order's state shape.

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

## Limits and follow-up

The Cohesive implementation makes two audit reads and loads the partition's bounded typed
hold events to resolve one change. The default event limit is 1,000 rows across the
partition. A subject-scoped lookup by trusted action ID would avoid this cost and remove
the manual correlation. Both references assume intact event and audit storage. A missing
link for a new hold could otherwise look like an old unknown reason. No concurrent mixed
writer, throughput or authoring comparison is made here.

## Reproduce

Follow [H3](../daily-shipped-units/README.md#reproduce) first. Keep its private outputs,
packages and environment. Use fresh output directories.

```sh
python3.11 "$tasks/hold-reasons/qualify_holds.py" "$scratch/daily-conventional" "$scratch/holds-conventional"
python3.11 "$tasks/hold-reasons/qualify_holds.py" "$scratch/daily-cohesive" "$scratch/holds-cohesive"
```

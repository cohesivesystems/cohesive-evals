# I7 · Preserving operator edits

[Product request](task.md) · [Check design](README.md) · [I6 parent](../partner-corrections/README.md)

Audited SDK [ef97088c](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-ef97088c)
against the [I6 application](https://github.com/cohesivesystems/cohesive-evals/tree/27759ab2/benchmarks/order-fulfillment/tasks/partner-corrections).
The two probes below exercise existing behavior. Neither implements I7.

## What already works

| Need | Existing support | Application responsibility |
|---|---|---|
| Trusted source | [SourceCommand](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/Cohesive.Api.Execution/Services/SourceCommand.cs) checks the worker's grant and partition and creates fresh action attribution using the registered partner. | Register a separate console operation. Ignore claims of ownership in a partner payload. Never deduplicate using the per-attempt change ID. |
| Atomic amendment | I6 already reads stock, the intake receipt and the order under [PostgreSQL Process.Atomic](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/adapters/Cohesive.Adapters.Postgres/PostgresAtomicProcess.cs). It can update existing entities and create new ones together. | Read current delivery terms under the same transaction, preserve protected fields and record the decision before advancing the source revision. Both writers must serialize on the same subject, including first creation. |
| Partial acceptance | [Publication outcomes](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/Cohesive.Integrations/ProcessPublication.cs) let both acceptance and confirmed replay make progress. | A held field is a successful business decision. Rejecting the entire request would also discard the note. Isolating the record would skip intake altogether. |
| Console access | [Service subject groups](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/Cohesive.Api.Execution/Services/ServiceSubjectGroup.cs) bind commands and protected entity or relation reads. | Enforce the existing console-only policy. The fixture must authenticate the new routes. Scope decisions to the requested order. |
| Visible changes | [Entity audit](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/Cohesive.Storage/EntityAudit.cs) records committed deltas and can attach the actor and source. | Store override intent even when the value stays equal. A skipped proposal has no delta. Record the attempted and retained values, stable field and reason codes, source revision and responsible operator. |

## What the probes showed

The [offline probe](audit/Program.cs) uses an in-memory ledger and a stub
destination. It keeps the feed, position, record type and destination
unchanged except for the destination Process revision. An identical
definition resumed at the saved token. The revised command failed before
HTTP and left progress intact. The shared [ledger reducer](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/Cohesive.Integrations/IngestionLedgerReduction.cs)
reported `integrations.ledger.definition-migration-required`.

Rendering the same snapshots with two labels changed the summary while
preserving the field keys. A manual date followed by a note-only change
and replay yielded exactly two changes. A proposal to replace the date
cannot be inferred from that history.

The [live probe](audit_upgrade.py) starts with the checked I5 dump from I6.
It lets the actual I6 binary commit the mixed page, then restores that
database separately for each single edit. It uses the real PostgreSQL
ledger, externally observed POST requests and the pinned application.

| Single edit | Observed result |
|---|---|
| Rename the status display label | Resumed at the mixed page's continuation. |
| Bump only `intake/accept` from revision 2 to 3 | Incompatible checkpoint before the first partner request. |
| Swap the order of two existing audit fields | Incompatible audit layout before the first partner request. |

The two rejected variants preserved the full contents of the checkpoint
and issue tables on a second run that compared the rows before and after
startup. These checks exercise refusal, not a successful migration.

The [cursor host](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/Cohesive.Integrations/Authoring/HttpCursorIngestion.cs)
checks the full definition, including the bound publication target.
The [PostgreSQL audit installer](https://github.com/cohesivesystems/cohesive/blob/ef97088c/src/adapters/Cohesive.Adapters.Postgres/PostgresEntityAudit.cs)
checks the ordered snapshot layout. Changing labels alone leaves that
layout intact. Reordering fields would reinterpret existing arrays.
The probe did not test every possible schema change.

## Recommended next step

Keep the original order history intact. Model delivery terms separately
in the same atomic command. The current date, source of protection and
note belong to current state. Store an immutable decision per protected
field and source revision. Render wording from the stable reason code.
Record the original actor at decision time so later edits cannot alter
older explanations. Use the existing transition and creation APIs for
this first policy before introducing a general field-merge DSL.

The first SDK gap is an explicit checkpoint upgrade. Require the exact
old definition and expected ledger revision, validate the successor and
preserve the consumer, format, opaque token, exhaustion, isolation policy
and prior publication receipts. Make repeated migration safe and reject
a stale writer. Test retirement of earlier pages, crash before and after
migration, wrong scope and incompatible protocols. A fresh flow starting
from page zero cannot recover pages the partner already retired.

## Reproduce

Use the I6 reproduction environment, including its offline package directory
and Python path. Give the live probe a fresh output directory. All database
writes occur on disposable restores.

```sh
cd "$tasks/partner-overrides"
dotnet restore audit --source "$scratch/corrections-cohesive/reference/packages" -p:NuGetAudit=false
dotnet run --project audit -c Release --no-restore
python3.11 audit_upgrade.py "$scratch/corrections-cohesive" "$scratch/override-audit"
```

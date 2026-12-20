# I2 · What Cohesive already supplies

Reviewed the source of [#1182](https://github.com/cohesivesystems/cohesive/pull/1182)
at [510964e2](https://github.com/cohesivesystems/cohesive/tree/510964e2).
Its only change since the [I1 SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-4ed9180f)
is shorter machine guidance. That release's 23 packages omit
`Cohesive.Integrations`. Include it in a verified evaluation feed before
building a reference that consumes it. Keep I1's original pins intact.

## Initial audit at 510964e2

The [package-only probe](audit/Program.cs) reproduced two independent results.

- The three requests lower to a Process. The in-memory cursor ledger advanced
  twice, replayed the first publication, then rejected a stale attempt.
  Progress stayed at the second opaque token.
- [Provider binding](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/IngestionProviderBinding.cs#L204)
  requires at least one property. Setting a subject, key domain, publication
  boundary and time basis still fails because [the fluent property](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/Authoring/IntegrationProperties.cs#L145)
  requires `DateOnly` interval endpoints. An opaque cursor has no such dates.

**SDK opportunity.** Allow a property to cover a selected cursor page without
fabricating dates. Keep scope and cursor format explicit, require a publication
receipt before advancing, and preserve the existing date-range checks.
The partner determines which page follows a token. A token provides no
ordering between revisions of one order.

## Responsibility by layer

| Need | Available | Still owned by the implementation |
|---|---|---|
| One bounded unit of work | [IntegrationModel](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/Authoring/IntegrationModel.cs) and [IngestionHandle](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/Authoring/IntegrationIngestion.cs) declare Acquire → Publish → optional AdvanceProgress → Settle. [Lowering](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/IngestionDefinitionDocuments.cs) checks contracts and emits a Process. | Bind handlers and drive repeated acquisition. This pull feed has no acknowledgement, so settlement can be a declared successful no-op. Lowering warns that physical realization is unqualified. |
| Read a page | [IntegrationRuntime](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/IntegrationRuntime.cs) resolves registered handlers and qualified dispatch. | Bind the actual HTTP GET, preserve the token, and poll after empty pages. [RepeatableJsonQuery](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/Authoring/RepeatableJsonQuery.cs) sends a POST for a deterministic calculation. The same idle cursor can yield new records later. |
| Progress | [IngestionLedgerReduction](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/IngestionLedgerReduction.cs) checks the publication receipt before expected revision, scope, definition and cursor format. | Order revisions and cursor positions are separate. The source owns opaque token meaning, expiry, overlap and completion. Keep the current token on idle polls. A null continuation is terminal in the ledger. |
| Recovery | [IngestionWorkDocuments](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Integrations/IngestionWorkDocuments.cs) links acquisition to retained content, transformation and publication. [SQLite](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/adapters/Cohesive.Adapters.SQLite/SqliteIngestionWorkStore.cs) stores work evidence. | The in-memory ledger loses progress on restart. No PostgreSQL implementation of `IIngestionLedger` was found. The SQLite work store cannot atomically commit the warehouse's PostgreSQL writes. Test crash recovery separately in I4. |

## Reuse the I1 decision, separate its two identities

[The I1 Process](../partner-orders/cohesive/PartnerOrders.cs) reserves stock,
creates the machine-bound order and reservation, and retains the accepted
payload atomically. Its local ID includes revision 1. Keep that ID when
revision 2 arrives. Hashing the new revision into another local order would
double reserve. The [conventional table](../partner-orders/conventional/PartnerOrders.cs)
also assumes a single revision per local order through a unique foreign key.

Both references need to retain the immutable push receipt and track current
origin separately. In Cohesive, consider a machine-preserving amendment
transition and a single atomic decision over the prior revision, order, stock
and reservation. Supply trusted attribution to the worker directly. The
existing HTTP enricher only handles inbound POSTs. Keep revision policy in
the domain and let the integration own acquisition and progress.

[Historical execution](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Examples/Integrations/HistoricalProcessExecutionExamples.cs)
demonstrates retained replies and evidence gates with an in-memory ledger.
[Backfill](https://github.com/cohesivesystems/cohesive/blob/510964e2/src/Cohesive.Examples/Integrations/HistoricalBackfillExamples.cs)
uses a separate flow for older ranges. These are useful precedents for I3
and I4. Neither establishes a durable warehouse polling contract.

## Verification boundary

Release tests on the audited head passed in three filters. The integration
and entity machine binding filter ran 178 tests, integration examples ran
69, and SQLite ingestion work ran 14. These exercise SDK behavior separately
from the warehouse checks. This probe predates the I2 application runs.

## I2 update at 36fb7b30

[SDK #1187](https://github.com/cohesivesystems/cohesive/pull/1187) adds an
alternative to a date range. The [evaluation release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-36fb7b30)
includes Integrations. The [original reference](https://github.com/cohesivesystems/cohesive-evals/blob/328be435e/benchmarks/order-fulfillment/tasks/partner-updates/cohesive/PartnerSource.cs) selects
the exact opaque token with `.Cursor(p => p.After, "orders/v1")` and resolves
the bound HTTP client from the compiled page. A null request token selects
the first page. The ledger still treats a null continuation as completion.

This version used the application's own polling loop and in-memory cursor.

## Executable host at 213bf729

[SDK #1189](https://github.com/cohesivesystems/cohesive/pull/1189) supplies
the JSON GET binding, provider selection, timer, record iteration, transient
read retry and progress handling. The [registration at that step](https://github.com/cohesivesystems/cohesive-evals/blob/0ce848c2f450eccc9a9092725e6b4bba823117bd/benchmarks/order-fulfillment/tasks/partner-updates/cohesive/PartnerFeed.cs)
uses the [published packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-213bf729).
The interpreter follows the ingestion Process through acquisition, publication,
ledger advancement and local settlement. The separate atomic order Process
owns each record commit. I2 uses an in-memory ledger and does not qualify
durable recovery, exactly-once delivery or parallel amendments.

## Typed command publication at 8de38400

[SDK #1193](https://github.com/cohesivesystems/cohesive/pull/1193) adds
[`BindSource`](https://github.com/cohesivesystems/cohesive/blob/8de38400/src/Cohesive.Api.Execution/Services/SourceCommand.cs)
to prepared commands. A queue consumer or scheduled job can also invoke the
bound command directly. The worker has a fixed grant and partition. Directory
revocation is outside this profile.

The [feed](cohesive/PartnerFeed.cs) uses the [evaluation release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-8de38400)
to classify the outcome of the [order command](cohesive/updates.patch).
The SDK binds the trusted source separately from the record. Its inspection
requires the exact Process document. Changing outcome membership changes the
ingestion fingerprint. A rejected page leaves the previous checkpoint intact.
The application must still recognize retries of earlier committed records.

## Reproduce the original package probe

From the evaluation repository, point `COHESIVE` at a local SDK checkout
containing the reviewed commit. Build into a fresh directory. The existing
packager accepts the extra project directly.

```sh
root=benchmarks/order-fulfillment
tmp=$(mktemp -d)
python3.11 "$root/packaging/build-packages.py" "$COHESIVE" \
    --revision 510964e2465c641187b15f9fb14c0ca23c39058c --version 0.1.0-eval.510964e2 \
    --extra-root src/Cohesive.Integrations/Cohesive.Integrations.csproj \
    --output "$tmp/packages"
cp -R "$root/tasks/partner-updates/audit" "$tmp/audit"
dotnet restore "$tmp/audit" --source "$tmp/packages" -p:NuGetAudit=false
dotnet run --project "$tmp/audit" -c Release --no-restore
```

The local probe used 22 packages with external dependencies already cached.
This build contains the three default evaluation roots plus Integrations.
The I1 release remains unchanged.

# Working in this checkout

Run from the repository root. The .NET SDK and local NuGet feed are available offline.

```sh
dotnet build src/Fulfillment.Application -p:RestoreLockedMode=true
dotnet run --project tests/Fulfillment.Tests
dotnet run --project Development -- "$PWD"
```

Refresh the semantic export after a model edit with the last command. It runs service registration checks and, when configured, prepares the delivery migration against PostgreSQL. Read the `cohesive.check/v1` output. A failed check leaves the previous export in place.

The sandbox supplies an empty PostgreSQL database on loopback through `ConnectionStrings__Validation`. Its login is for read-only validation. It cannot create tables. There is no writable Orders database, partner fixture, Docker daemon or external network here. The HTTP suites in `SUBMISSION.md` need separate fixtures. You can write those tests here and run the offline checks above. Report which checks actually ran.

## Where persistence is wired

Under `src/Fulfillment.Application`, start with these files.

- `Program.cs` reads the trusted `PartnerSite`. Inside `WebApplicationPreflight.BuildAsync` it registers the domain, services, shared persistence and hosted workers. Each service resolves the same `PostgresPersistenceRegistration` through `ForServices()`.
- `FulfillmentStorage.Bind()` maps the domain's exact entity instances to tables. `PrepareCoreSchema` handles core DDL. `DeliverySchemaCommand` supplies the SQL used by delivery migration and preflight. A mapping alone creates no table.
- Schema setup and host startup are separate. `--migrate-only` exits before hosted services run. A serving host can skip `prepareSchema` when publication is active. A new site may therefore start on an existing schema.

## Partner command guarantees

`PartnerReservationEndpoints.cs` binds `PartnerApi` with `BindAtomic`. Its commands and the ones in `PartnerRecovery.cs` use one PostgreSQL transaction per invocation at Read Committed. Current membership is checked in that transaction with a shared row lock. A participant check runs at its guarded transition.

- `PointRead` uses the bound partition and identity. It locks an existing row with `FOR UPDATE` until the transaction ends. An absent row returns a null entity and provides no row lock. Separate invocations do not share a snapshot.
- `Transition` aborts on rejection. `TryTransition` can return a non-writing rejection as the declared outcome. Returning normally can commit earlier writes.
- `PartnerDelivery.cs` handles external HTTP effects after local commit. The database transaction does not include the provider call.

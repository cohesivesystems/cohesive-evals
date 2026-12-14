# Can the existing host adopt atomic admission?

**Yes, with one shared ownership convention.** This post-session replay replaces the MCP submission’s settlement store and three direct routes on the same application SDK. It keeps the ASP.NET host, authorization store, settlement table, delivery effects and worker. Neither author received the replay. Their grades and charges are unchanged.

## What the author saw

The [MCP arm’s trace](../cohesive-mcp/events.jsonl.gz) shows two working patterns available before the first implementation.

- At line 7 the author read the existing payment authorization store and endpoints. At 31 it used the same admission structure for settlement, including a conditional SQL insert, random provider keys, conflict handling, a prepared transition in a transaction and direct ASP.NET routes.
- At 17 the CLI returned the [library example](https://github.com/cohesivesystems/cohesive/blob/d4e0ff8df19d81c4638f82b26735143d20d2d365/eng/examples/atomic-service/Program.cs#L76-L126). It builds a new application and storage model. At 26 the author looked up lower-level transition and delivery helpers. The last usage update before line 31 recorded 32,278 of 60,000 charged tokens. The cutoff happened later.

The author adopted hosted delivery and never attempted to compile the atomic service. Reusing the surrounding code is a plausible explanation. We cannot tell whether the author considered the integration cost or encountered the field issue below.

## What the replay changed

[Two atomic processes](cohesive-mcp.patch#L90) read the order first, serializing admission for the same order. Capture reuses an existing settlement or creates one from an authorized payment. Refund applies the submitted transition, including its repeat case. [One service](cohesive-mcp.patch#L147) declares the write outcomes and the protected status read.

The [host](cohesive-mcp.patch#L174) supplies the [three PostgreSQL mappings](cohesive-mcp.patch#L249) to the service through an existing DI overload. No root application model is required.

```csharp
builder.Services.AddCohesiveServices(new SettlementApi(domain), (services, _) =>
    new(services.GetRequiredService<SettlementStorage>().Persistence.ForServices()));
// After building the existing host
await app.MapServicesAsync<SettlementApi>();
```

This still requires one transaction owner. The replay registers the authorization table again because the existing authorization store keeps its mapping private. For new rows, capture and refund keys prefix the authorization’s unique persisted provider key with the operation. Upgrades preserve both keys on existing rows.

## What failed

Order exposes `partition` and both payment records originally exposed `Partition`. All map to `partition_key`. The [identity policy](https://github.com/cohesivesystems/cohesive/blob/d31e91ea7fb8541af8c4f48046cc16960ad6266c/src/Cohesive.Api.Execution/Services/IdentityServiceInvocationAuthorization.cs#L41-L47) checks the exact logical field on **every** loaded resource. With the [original names and the payment convention](mixed-fields.patch), registration succeeded and the first order read was denied. Refund before capture returned [403 instead of 409](results/mixed-fields.json) with [zero processor calls](results/mixed-fields.attempts.json). Aligning both payment records with the order through `JsonPropertyName` fixed the denial without a database migration.

A useful SDK follow-up is to validate this policy’s declared field on each accessible entity during binding. A missing field should name the entity and field at setup. A real ownership mismatch should still deny access at runtime.

## Checks

- [Standard recovery](results/grade.json), [pending retries](results/pending.json) and [64 wire replays](results/wire.json) matched the submitted grades. Both [capture](results/upgrade-capture.attempts.json) and [refund](results/upgrade-refund.attempts.json) replacements recovered the lost reply by lookup. Each upgrade had one POST per operation.
- [Read-only](results/read-only.json) and [write-only](results/write-only.json) callers received empty 403s for denied operations on both an existing and an unknown order.
- The [submitted commands](results/submitted-tests.json), [earlier payment case](results/retained-payment.json) and [3,452 lifecycle comparisons](results/retained-offline.json) reproduced the frozen outputs. The [reproduction command](../../../../settlement/README.md#existing-host-admission-replay) covers recovery, upgrades, grants and the mixed-field control.

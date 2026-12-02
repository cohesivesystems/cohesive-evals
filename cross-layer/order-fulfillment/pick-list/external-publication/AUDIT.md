# External publication capability audit

SDK source `08e7bc47c5ec1bd6ccf3ff60501897d823399f65`. Both candidates start at evals `f54873ed4ee703b05582bed7d80a614a119b4fc6`.

| Question | Evidence | Consequence for implementation |
|---|---|---|
| Can Cohesive reuse the eligibility calculation? | #79 executes the quarantine-aware `RelationQuery<string, Pick[]>` through its prepared PostgreSQL reader. The audit compiled that same method and selected its complete aggregate output. | A publisher can invoke that reader with an affected location and use its entire ordered result. EF can invoke its existing LINQ query in the same way. |
| Can the existing SDK derive publication directly from that terminal? | The generic materialization declaration built. Preparation with Aspire’s inverse-traversal policy returned `materialization.relation.outputUnsupported`, requiring one complete rooted Relation output. [Executable](audit/Program.cs) · [Observed diagnostic](audit/result.json) | The direct declaration cannot supply location impacts, page refill or an executable publication job on this pin. An explicit location-level recompute is a candidate approach. Any revised SDK gets a distinct pin and a fresh admission result. |
| What can the target already do? | The Elasticsearch adapter implements isolated generations, versioned bulk writes and atomic read-alias publication. Aspire’s example hydrates an order-rooted relation, tracks a PostgreSQL replication position and catches up a shadow generation. Its example leaves promotion and scheduling to the host. [Target](https://github.com/cohesivesystems/cohesive/blob/08e7bc47/src/adapters/Cohesive.Adapters.Elastic/README.md) · [Aspire example](https://github.com/cohesivesystems/cohesive/blob/08e7bc47/eng/examples/aspire-first/OrderMaterialization/README.md) | These are reusable SDK components to evaluate. Live end-to-end publication of this location page, alias reads during source outages, and rebuild correctness still need qualification. |
| Does the eval pin include the Elastic adapter? | The #77 [package manifest](../replay/linq/dependency-manifest.json) includes the PostgreSQL and Storage assemblies. It omits `Cohesive.Adapters.Elastic`. | For native target use, publish and checksum the matching adapter before candidate runs; keep package acquisition distinct from behavior. |

**Reproduce the admission check.** Build the quarantine-aware Cohesive host with the [#79 commands](../quarantine/README.md). From this directory, point the audit at the generated project:

```sh
host=/tmp/quarantine-build/cohesive
project="$host/src/Fulfillment.Application/Fulfillment.Application.csproj"
dotnet restore audit/Audit.csproj -p:PickListProject="$project" --configfile "$host/NuGet.config"
dotnet run --project audit/Audit.csproj -p:PickListProject="$project" --no-restore
```

This check runs offline through the SDK's public generic materialization API. Reflection is confined to invoking the host's private query factory. No database server or candidate changes are required for the audit.

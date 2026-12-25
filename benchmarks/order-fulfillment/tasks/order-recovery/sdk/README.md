# H2 · SDK recovery replay

[SDK PR](https://github.com/cohesivesystems/cohesive/pull/1148) · [Evaluation prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-c9a50f63) · [PostgreSQL overlay](postgres.patch) · [Cosmos overlay](cosmos.patch) · [Operator](operator.patch)

The original H2 PostgreSQL solutions remain frozen. This replay replaces their application-owned recovery SQL on the Cohesive side. It measures whether the SDK can satisfy the same product checks. It is a development reference with a newer SDK, so it cannot measure independent author adoption.

## Application code

Both stores add one declaration. The public audit field list remains unchanged.

```csharp
var orderRuntime = EntityRuntime.For(domain.Orders).Recoverable().Audit(a => a.WithAttribution()
    .Field(x => x.Status, "Status")
    .Field(x => x.ShippingHold, "Held", name: "held")
    .Field(x => x.Remaining, "Remaining")
    .Field(x => x.Released, "Released allowance")
    .Field(x => x.CancelledUnits, "Cancelled units", name: "cancelled"));
```

| Responsibility | PostgreSQL | Cosmos |
|---|---|---|
| Existing state | Existing `BindAsync` enrolls the table under lock | `await orderStore.EnrollRecoveryPartitionAsync(Scope)` before serving |
| Later writes | Database trigger in the writer transaction | Extra immutable item in the enrolled writer's partition batch |
| Operator binding | `persistence.Recovery(domain.Orders)` | `orderStore.Recovery` |
| Repair | `await recovery.RestoreAsync(partition, ids)` | Same call |

The app still chooses the protected entity, authorized maintenance environment and target IDs. The operator exits before starting HTTP. Shipment, stock credit, cancellation, audit formatting and historical reads are unchanged. The [Cosmos observer](RecoveryFixture.cs) is evaluator-only.

This is a private ordered replacement stream for offline recovery. Normal reads still use current projections. The SDK's separate Marten event-authoritative read attachment remains incompatible with prepared local transitions. The recovery path does not require it.

## Evidence

| Final SDK | Repairs | Gap rejected atomically | Historical balances | Attribution | Audit | Cancellation observations |
|---|---:|---|---:|---:|---:|---:|
| PostgreSQL | 4/4 | Yes | 35 | 12 | 15 | 310 |
| Cosmos emulator | 4/4 | Yes | 35 | 12 | 15 | 310 |

[PostgreSQL](postgres-results.json) uses the exact dump from the [original H2 run](../postgres-results.json). [Cosmos](cosmos-results.json) starts from the H1 opening fixture, runs the A1 grant, A2 grant and H1 reads, then upgrades the same logical partition. Its physical documents and generated IDs are independent. The comparison uses the [unchanged public ledger](../recovery_checks.py).

Both H2 runs require two losses and four repairs, a witnessed aborted credit, an unchanged public retry and continued writes after repair. The observer checks complete private state and every other row version or document ETag. After the last public read, the grader removes an interior replacement and verifies refusal without partial repair. No live external provider participates.

The runner also applies the original H1, A2, A1 and cancellation schedules on separate clean restores. The same loss scenario passed before partition enrollment moved from application code to the SDK. Only the final package is scored here.

## Reproduce

First run [H1](../../historical-balance/README.md#reproduce) and [H2](../README.md#reproduce). Keep the same shell variables. Use a new output directory per run.

```sh
gh release download eval-sdk-c9a50f63 --repo cohesivesystems/cohesive --dir "$scratch/recovery-sdk"
python3.11 "$tasks/order-recovery/sdk/qualify_sdk.py" "$scratch/postgres" "$scratch/recovery-sdk" \
    "$scratch/replay-postgres" --checkpoint "$scratch/recovery-postgres/checkpoint.dump"
python3.11 "$tasks/order-recovery/sdk/qualify_sdk.py" "$scratch/cosmos" "$scratch/recovery-sdk" \
    "$scratch/replay-cosmos"
```

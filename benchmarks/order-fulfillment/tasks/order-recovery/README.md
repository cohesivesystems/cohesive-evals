# H2 · Recover lost order rows

[Live shipping reads from quantity events](events/README.md) · [SDK replay on PostgreSQL and Cosmos](sdk/README.md) · The original SQL controls and reports below use the H1 SDK pin.

[Issue #446](https://github.com/cohesivesystems/cohesive-evals/issues/446) · [Product request](task.md) · [Additional practice constraint](practice.md) · [Independent ledger](recovery_checks.py)

Both [H1](../historical-balance/README.md) applications use the same PostgreSQL recovery code. Only the order table, identity column and existing audit trigger differ. The comparison measures feasibility and recovery behavior. It cannot establish an SDK authoring advantage.

## Fork at the same point

Run the A2 operator's second grant on top of the A1 grant, create a bystander, then check the earlier revisions through H1. Save one dump per application. Restore that exact dump independently for each design. Give authors only the product request in the open arm. Add the practice constraint in the stream arm.

| Design | At cutover | On a changed order | Repair authority |
|---|---|---|---|
| Open reference | One private copy per order | Replace the copy | Latest committed copy |
| Ordered stream | One private opening entry per order | Append a complete replacement at the next position | Contiguous replacements from position 1 |

The [binding](postgres/binding.py) selects one statement for each policy. The [trigger](postgres/recovery.sql) runs in the same transaction as the order write and any inventory credit. It rejects a write if the old row disagrees with the retained head. The [stream guard](postgres/append_only.sql) also rejects ordinary edits to prior entries. A single accepted edit changes an order once in this workload. Multiple writes in one transaction would record multiple images.

The stream contains **state replacements**. Its position 1 is the complete state at H2 cutover. For example, the sample order is already at public revision 2. Earlier redacted revisions stay available for display. No earlier private states are inferred.

## Failure and recovery

1. Reject an excessive shipment, ship one unit and cancel two. Abort another order's cancellation at commit, after both order and inventory writes. Require the existing fault witness and unchanged row versions.
2. Stop the host. In a disposable restore, remove only the two current rows. Compare all other table contents and row versions before and after loss. The operator receives only the two IDs.
3. Rebuild both orders, then rebuild again. Hash every application column, including the private notes and any semantic versions. Only reconstructed rows may acquire a new PostgreSQL row version. The second repair must preserve every version.
4. Restart and compare all earlier balances and complete public histories. Retry the successful cancellation with no write. Cancel the restored, still-active order and repeat both loss and recovery.

The [fixture](postgres_fixture.py) runs two deliberately wrong repairs inside transactions that always roll back. Dropping a private value must fail `omit-private/complete-state`. Crediting stock again must fail `credit-again/other-rows`. Stream-specific checks inject a missing middle entry, a stale projection and an attempt to rewrite the opening. The missing entry belongs to the second subject, so the first repair must roll back too.

## Qualification

Each row starts from a clean restore. The inherited counts cover historical balances, attribution checkpoints, audit checkpoints and cancellation observations respectively.

| Application | Recovery design | Repairs | Defects caught | Inherited checks |
|---|---|---:|---:|---|
| [Conventional](conventional-results.json) | Latest copy | 4/4 | 2/2 | 35 / 12 / 15 / 310 |
| Conventional | Stream | 4/4 | 2/2 | 35 / 12 / 15 / 310 |
| [Cohesive](postgres-results.json) | Latest copy | 4/4 | 2/2 | 35 / 12 / 15 / 310 |
| Cohesive | Stream | 4/4 | 2/2 | 35 / 12 / 15 / 310 |

## Limits and SDK fit

- These are single-warehouse reference solutions. A maintenance owner runs a one-time cutover and locks the order table for repair. Only the two known capture triggers are suspended inside the repair transaction. The evaluator alone bypasses referential checks to simulate physical loss in a disposable copy.
- Assume the recovery store survives intact. Gap detection does not prove an intact suffix. This fixture has no external provider. The host is stopped during repair and all persisted pending work is included in the unchanged-row check.
- On the pinned [SDK](../historical-balance/SDK-AUDIT.md), [local transitions](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/adapters/Cohesive.Adapters.Postgres/PostgresLocalTransaction.cs#L65-L66) used by cancellation reject a history attachment. [Projection rebuild](https://github.com/cohesivesystems/cohesive/blob/845e98907d4ec59ac3ec497398372ce88ec6654b/src/adapters/Cohesive.Adapters.Postgres/PostgresEntityHistory.cs#L131-L146) upserts the row. A native SDK replay needs enrollment of existing rows, participation in the stock transaction and a repair path that preserves audit history and skips an already-correct row.
- Cosmos is a separate placement. Its enrolled audit snapshots omit private state. A portable recovery binding would need to stage complete state in the same partition batch, preserve the audit cursor and fence later writes after reconstruction. These PostgreSQL results do not qualify Cosmos.

## Reproduce

Run [H1 qualification](../historical-balance/README.md#reproduce) first. Keep its `scratch`, `tasks` and `PYTHONPATH` settings. The runner requires the private H1 output directories including their dumps. Only hashes and check outcomes are published.

```sh
export PYTHONDONTWRITEBYTECODE=1
for store in conventional postgres
do
    python3.11 "$tasks/order-recovery/qualify_recovery.py" "$scratch/$store" "$scratch/recovery-$store"
done
```

The [runner](qualify_recovery.py) treats build and setup failures separately. It reruns the inherited schedules on separate restores with each policy installed. Compare named checks across runs. Dump hashes and race order may vary. No author sessions or changes to v1 scores.

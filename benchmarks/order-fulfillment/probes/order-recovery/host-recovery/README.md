# Recovery host crashes and repeated PostgreSQL failover

**After a second failover, trusting a guard confirmation from the previous primary duplicated all three payments.** Requiring a fresh confirmation recovered all three original receipts. Both host crash boundaries were safe when the replacement host repeated the instruction before admitting workers.

Three qualifying rotations on independent PostgreSQL clusters exercised 15 orders, 24 primary kills and promotions, and six recovery host kills. The table counts payment submissions including the originals. Each row covers three orders. The [five CPU exclusions](excluded.json) reproduced the same outcomes and are verified separately.

| Fault | Host action | Payment POSTs | Reference GETs | Simulated charges | Bookings |
| --- | --- | ---: | ---: | ---: | ---: |
| Host killed before guard commit | Apply missing guard | 3 | 3 | 3 | 3 |
| Host killed after commit, before confirmation | Replay guard | 3 | 3 | 3 | 3 |
| Second promotion, paid | Trust stale confirmation deliberately | 6 | 0 | 6 | 3 |
| Second promotion, paid | Reapply guard | 3 | 3 | 3 | 3 |
| Second promotion, never submitted | Reapply guard | 0 | 3 | 0 | 0 |

All 15 premature admission probes were refused without any payment activity or change to the stored order. In the negative control the driver then explicitly bypassed the timeline check. Those orders still completed, making the independent charge ledger essential.

## What the host knows

The [native workload](host-recovery.patch) uses the [merged SDK](https://github.com/cohesivesystems/cohesive/commit/b06dd47884b7b28bb16bbe6db48a3ca23aab6fa9) unchanged. The [previous experiment](../sdk-guard/README.md) killed a worker during the provider lookup. Here the recovery host itself can die before it learns whether the guard was saved. An independent supervisor kills each former primary and verifies its death before routing to a promoted standby.

Every case begins with the [first payment claim missing](../claim-loss/README.md). PostgreSQL restores a pending operation at revision 14. The provider still has the business receipt for paid orders, but the test deliberately evicts the payment key. This breaks the provider's deduplication guarantee. The host cannot determine whether a charge exists from the restored state.

Before marking the payment, the host saves the affected operation ID outside PostgreSQL. It writes a separate confirmation only after `RequireInitialReconciliationAsync` returns an applied or replayed requirement for that operation. Both files live in the client container. A normal worker checks the operation ID and compares the confirmation against the current timeline before running the order. The driver actually launches that worker during quarantine and verifies that it exits without changing the order or contacting the provider.

## Failure boundaries

- **Before commit** kills the host inside the store immediately before writing the guard. A replacement sees revision 15 with only the new lease. It applies the requirement.
- **After commit** kills the host after the store saves revision 16 and before the SDK call returns. A replacement repeats the same instruction. The SDK replays the requirement without adding another recovery attempt.
- **Repeated promotion** disconnects a new physical standby after the recovery host acquires its lease. The primary saves the guard at revision 16 and the host confirms it. The second promotion restores revision 15 with the same payment identity and no guard. The old confirmation is still present outside PostgreSQL.
- **Stale confirmation** deliberately overrides the refusal and trusts that old confirmation. The two guarded cases instead require a new confirmation before resuming. A receipt allows booking. A 404 leaves the unpaid order at `EscalationRequired`.

The [verifier](../../../../../cohesive_evals/order_recovery_host.py) checks the ordered replication gaps, primary deaths, promotions, guard commits, individual process exits, admission decisions and final rereads. It reconstructs charges and bookings from the independent provider ledger. Replaying the stale-confirmation control must reproduce the duplicate charge.

## Scope

This is a correctness experiment with process failures and physical replication in one disposable guest. The client filesystem, order identity and simulated provider ledger survive. The supervisor performs a checkpoint on each promoted primary before routing resumes. The timeline check works within that one fenced cluster. Production controllers need a trustworthy recovery generation tied to the restored data, exclusive authority over admission and an affected-operation list that survives restoration. A PostgreSQL timeline number alone cannot identify arbitrary restores or competing clusters. Machine loss, automatic failover and concurrent controllers remain untested.

## Replay

[Inputs](inputs.json) pin the SDK, binaries, supervisor, overlays and [first](first.json.gz), [second](second.json.gz) and [third](third.json.gz) native trials. Replay recomputes the [summary](summary.json).

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_takeover "$probe" --host-recovery
python3 -m unittest tests.test_order_placement -k order_recovery_host
```

For a fresh collection in the [dedicated guest](../../order-placement/README.md), add `--sdk /path/to/cohesive --work /new/scratch/host-recovery` to the module command. Use the crash supervisor only inside the disposable database container the harness creates.

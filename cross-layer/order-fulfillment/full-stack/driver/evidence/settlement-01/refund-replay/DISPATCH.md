# Can the SDK deliver an already admitted refund?

The [delivery replay](dispatch.patch) starts from the [atomic admission replay](../atomic-replay/README.md) on SDK `40ce9a2d`. The original application has already chosen a key for each capture and refund. Once a processor might have committed a movement, those keys must survive a binary upgrade.

| Responsibility | Where it lives |
| --- | --- |
| Refund admission | The existing `RefundAdmission` Process and service binding commit local intent. |
| Status | The endpoint reads the mapped entity through `IEntityRepository<PaymentSettlement>` in the local partition. |
| Provider recovery | The existing `BindIdempotentJson` bindings look up the retained key before attempting a POST. |
| Receipt recording | The worker applies a prepared transition inside a short local transaction and checks the exact receipt. |
| Application SQL | Table constraints, capture creation from an approved authorization, and selection of due work. |

[PostgresRequest](https://github.com/cohesivesystems/cohesive/blob/40ce9a2d1fe76987f0d0c68c001a3c277e226d59/src/adapters/Cohesive.Adapters.Postgres.Integrations/PostgresRequest.cs) creates a fresh key in its own intent table. It cannot safely take over a payment with an outstanding key. The [next replay](ENTITY-DELIVERY.md) uses a newer SDK to deliver from the same entity and record the receipt through a transition.

## Tradeoff

The application patch adds 83 lines and removes 127. The worker grows from 63 to 97 lines because it now owns scheduling and completion. A single PostgreSQL statement selects up to 32 due rows with `SKIP LOCKED` and advances their retry time before HTTP. The old worker wrote a 250 ms delay only after a failed call. The new schedule writes on every attempt and can delay a queued refund by up to one second after capture. It limits contention. A slow request can still overlap a retry, so correctness depends on provider deduplication.

## Upgrade checks

The [results](dispatch.json) cover two separate restores. The old build admits both commands. After the processor commits capture or refund and drops its reply, the grader kills the host, switches binaries and continues on the same stores. Four retries occur during the refund outage. The third restart must recover the original receipts, one capture and one refund. The [negative control](dispatch-control.json) changes only the replacement worker’s refund key.

## Reproduce

After [reconstructing the atomic copy](README.md#reproduce), use the same shell and run each restore separately.

```sh
cp -R "$trial/atomic" "$trial/dispatch"
patch_file=$(realpath "$replay/refund-replay/dispatch.patch")
(cd "$trial/dispatch" && git apply --no-index "$patch_file")
cp -R "$trial/atomic" "$trial/upgrade"
cp -R "$trial/dispatch" "$trial/upgrade/replacement"
input="$replay/settlement/cohesive-mcp/input"
for point in capture refund; do
    python3.13 "$d/warehouse_grade.py" settlement "$trial/upgrade" "$input" \
        "$trial/$point.json" --migration-arg=--migrate-only --settlement-upgrade-after "$point"
done
```

For the control, change only `refund.ExecuteAsync(row.Key,` to `refund.ExecuteAsync(row.Key + "-new",` in the replacement’s `PaymentSettlementWorker.cs` and repeat the refund cut. Require `recovered-retry-ledger` with two refunds of the same capture. For the ordinary checks, grade `$trial/dispatch` directly with the MCP input and the original migration argument.

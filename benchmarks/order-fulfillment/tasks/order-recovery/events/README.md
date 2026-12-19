# Shipping from an authoritative order stream

[Issue #457](https://github.com/cohesivesystems/cohesive-evals/issues/457) · [Request](practice.md) · [Evidence for conventional](conventional-results.json) and [Cohesive](postgres-results.json)

Support can still check shipping while both current orders are missing. Each PostgreSQL reference starts from its own [H2](../README.md) cutover dump, verified by hash. The application patches change the existing shipping GET. The original commands, audit policies and H2 observations stay in place.

## How to tell what owns state

The sample starts packed and held, with three units left and two released. [The reducer](events.sql) applies these facts in order.

| Event | Remaining | Released | Cancelled |
|---|---:|---:|---:|
| Opening at cutover | 3 | 2 | 0 |
| UnitsShipped(1) | 2 | 1 | 0 |
| RemainderCancelled(2) | 0 | 0 | 2 |

Only the opening contains the entire private order. Later quantity events carry units and any changed storage metadata. Other edits use sparse field changes. A stream position starts at one independently of the public revision number.

- **Writes** use the inherited domain logic to propose changes against a synchronous projection. Under the row lock a PostgreSQL trigger checks the old row against the folded stream, appends the fact, folds again and returns that reconstructed row. A mismatch aborts the transaction, including any stock credit and audit writes. A new order gets its opening on insertion.
- **Reads** use [the same shipping endpoint](ShippingRead.cs) with the original response type and access rules. It folds the stream without touching the current row. Unknown IDs return 404. An interior gap returns 503. Other reads continue to use their existing projections.
- **Repair** reconstructs the complete private order from the stream, including the version fence. It suppresses only the opening and audit triggers during insertion. No command is run again.

## Evidence of authority

[The observer](authority_checks.py) changes a held order's stored allowance from one to zero. The inherited endpoint reports zero. The stream reader reports one. Removing both orders twice preserves shipping answers with zero writes on each read. A gap blocks both repair and the affected read.

Finally the evaluator replaces only the sample stream tail in a disposable copy. The current row and audit still say Cancelled. The reader now reports Packed. Changing only the shipment from one unit to two changes (remaining, released) from (2, 1) to (1, 0). This deliberately inconsistent fixture is discarded.

## Bounds and SDK fit

Both references share a PostgreSQL implementation. This tests feasibility, with no agent or productivity comparison. The [SDK recovery replay](../sdk/README.md) remains separate. Its private replacement records support offline repair. For this practice variant the application supplies the quantity reducer, SQL binding and live stream reader. The [existing Marten history path](../../historical-balance/SDK-AUDIT.md) uses replacement actions and does not cover the prepared local cancellation transaction on this pin.

This is a single-warehouse, offline maintenance exercise. Stop writers while projections are absent. Existing orders cannot be deliberately deleted or re-keyed. The operator and stream are trusted. The fold detects interior gaps. Detecting a lost suffix would require an independent high-water mark. The implementation folds the entire stream and makes no throughput claim.

### SDK replay

The [two SDK replays](sdk/README.md) replace the application SQL reducer with a bound entity runtime.
Both reconstruct shipping from the stream. The derived control stores executed field changes.
The explicit variant also meets the quantity event requirement. The original SQL references and their evidence remain frozen.

## Reproduce

The checked-in reports retain their original runner hashes. The SQL runs predate the SDK replay.
The SDK runs at `670fda8f` used archived H2 checkpoints. Fresh H2 runs use the updated
fixture, runner and binding together. Both must reproduce the same complete recovery results.
Run `python3.11 test_parent.py` from this directory to check the provenance gate.

Keep the inputs and environment from [H2 qualification](../README.md#reproduce). Use fresh output directories. Earlier suites run on separate restores with the same event binding enabled.

```sh
for store in conventional postgres
do
    python3.11 "$tasks/order-recovery/events/qualify_events.py" "$scratch/$store" \
        "$scratch/recovery-$store/checkpoint.dump" "$scratch/events-$store"
done
```

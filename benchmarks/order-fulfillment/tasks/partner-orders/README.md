# I1 · Accept a partner order once

[Issue #403](https://github.com/cohesivesystems/cohesive-evals/issues/403) · [Product request](task.md) · [Checks](intake_checks.py) · [Runner](qualify_intake.py) · [Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

Start from [A2](../audit-attribution/README.md). This is the incoming order branch.
It does not inherit the later historical or event sourcing implementations.

Two partners send exactly the same ID, revision, SKU and quantity. The first
partner loses its acknowledgement. A local operator packs that order before a
later retry. The second partner submits four requests concurrently.

| Point | New orders | New reservations | Available | Stock activity |
|---|---:|---:|---:|---|
| Invalid orders and aborted commit | 0 | 0 | 7 | None |
| A loses acknowledgement | 1 | 1 | 5 | Partner A debits 2 |
| Restart, retries, conflicts and local pack | 1 | 1 | 5 | Unchanged |
| B submits, then both retry after restart | 2 | 2 | 3 | Partner B debits 2 |

## How the two references accept an order

[The conventional reference](conventional/PartnerOrders.cs) claims the partner,
external ID and revision with a unique insert. The receipt retains the accepted
SKU, quantity and local ID. A concurrent conflict waits for the winning transaction,
then reads and compares the original payload. Losing or rejecting a new reservation
rolls back the claim. The winner uses the existing stock rule and Stateless submit
command, A2 attribution and a single PostgreSQL transaction. The deferred foreign
key requires the new order to exist at commit.

[The Cohesive reference](cohesive/PartnerOrders.cs) uses one `Process.Atomic`
for the stock debit, machine-bound order creation, reservation and accepted
payload. The [domain and storage bindings](cohesive/route.patch) reuse the
existing Submit edge. The Draft initializer is decision evidence. Only Submitted
appears as the opening in history.

| Concern | Conventional | Cohesive |
|---|---|---|
| Order identity | Generate a local GUID, retained by the source key | Derive a local ID from partner, external ID and revision, retain the complete payload |
| Concurrent duplicate | Claim the unique source key first | Lock stock, then read the accepted payload before checking available units |
| Conflicting SKUs racing on one key | Compare the winner's stored content | The order creation fence rolls the losing transaction back |
| Local edit followed by retry | Read the stored receipt | Check the accepted payload independently of the current order state |
| Actor and source | A2 transaction-local action | A2 request context and entity audit conventions |

## Fault boundaries

- The [commit fault](fixture/rollback.sql) fires only when the order, reservation
  and stock debit are visible together. Only the physical table and ID column
  names vary between stores. A sequence survives rollback. Compare all
  application rows and row versions to the pre-attempt snapshot.
- The [fixture](fixture/identity.patch) supplies synthetic identities. It intercepts
  the completed 200 body and aborts the connection. The client must get no response
  bytes. Only the verifier reads that original receipt. The retry sends the original
  partner request without a local ID.
- Verify counts directly, then read each order's origin, reservation, history,
  activity and shipping state through the API. Replay and conflicts must leave
  every persisted row untouched. The submitted opening is not an edit.
  Run the inherited A2, A1 and cancellation schedules on separate restores.

| Deliberate fault | Required observation |
|---|---|
| Create a hidden extra order on retry | `restart/no-writes` |
| Commit an order outside the failing transaction | `abort/rollback` |
| Create an extra order during acceptance | `lost/effects` |
| Collapse both partners into one source | `partner-b/distinct` |
| Ignore a changed quantity | `restart/conflict` |
| Spoof the actor | `/inventory/sample-stock/attribution` |

Each reference passed the same product checks. All six controls per reference
failed at the required observations. Each retained 12 A2 and 15 A1 checkpoints
plus 310 cancellation observations across five schedules.

Separate development probes on fresh restores also passed in both applications.
Four concurrent requests for all seven units returned one receipt, preserved on
retry at zero stock. Four pairs of different SKUs competing for the same source
revision each yielded one acceptance, one conflict and one debit. These probes
are outside the frozen I1 score.

An initial fixture used environment names with hyphens. The host did not receive
the partner credentials and returned 401. The rerun uses underscore names.
Only a compiled implementation failing its named observation counts as detection.

## SDK support and limits

[The earlier compiler](https://github.com/cohesivesystems/cohesive/blob/59c0d449/src/Cohesive.Transitions/Compilation/TransitionStaticCompiler.cs#L251-L252)
refused any creation on a machine-bound entity. [Cohesive #1182](https://github.com/cohesivesystems/cohesive/pull/1182)
uses the embedded machine's initial state. On [4ed9180f](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-4ed9180f)
the app can initialize a Draft and take the ordinary guarded edge in one decision.

```csharp
OpenSubmitted = orders.Transition<AcceptedOrder, bool>(new("example/order/open-submitted"), new("1"), t => t
    .CreatesFrom(new("draft"), x => new Order(x.Id, x.Partition, OrderStatus.Draft, false, x.Quantity, 0, "", 0))
    .Move(lifecycle.Submit, (_, _) => false)
    .Return(true));
```

The app owns the source key encoding, payload comparison, partner and operator
access, HTTP responses and receipt projection. It uses `PrepareAtomic` with the
existing A2 identity fixture and reads the atomic conflict code from execution
evidence. An insert conflict alone cannot establish replay. The stock-first
approach takes a stock lock even for a retry. These runs measure correctness only.

I1 is a synchronous push. The HTTP exchange supplies the request and acknowledgement.
[Integrations](https://github.com/cohesivesystems/cohesive/blob/4ed9180f/src/Cohesive.Integrations/README.md)
can compose acquisition, publication and settlement. Cursor-based retrieval
belongs to I2.

## Reproduce

Use the [A2 prerequisites](../audit-attribution/README.md#reproduce). Preserve the
private A2 outputs and upgrade only the I1 copy. From the repository root run

```sh
export PYTHONPATH="$PWD"
tasks=benchmarks/order-fulfillment/tasks
scratch=$(mktemp -d)
python3.11 "$tasks/build.py" "$scratch/pair"
gh release download eval-sdk-147e7120 --repo cohesivesystems/cohesive --dir "$scratch/previous"
gh release download eval-sdk-845e9890 --repo cohesivesystems/cohesive --dir "$scratch/current"
gh release download eval-sdk-4ed9180f --repo cohesivesystems/cohesive --dir "$scratch/intake-sdk"
for store in conventional postgres
do
    python3.11 "$tasks/audit-attribution/qualify_activity.py" "$scratch/pair" "$scratch/$store" \
        --store "$store" --prior-sdk "$scratch/previous" --sdk "$scratch/current"
done
python3.11 "$tasks/partner-orders/qualify_intake.py" "$scratch/conventional" "$scratch/intake-conventional"
python3.11 "$tasks/partner-orders/qualify_intake.py" "$scratch/postgres" "$scratch/intake-cohesive" \
    --sdk "$scratch/intake-sdk"
```

The H1 previous-project seals verify the assembled A2 applications before any H1
modifications. Dump hashes vary by run. No author sessions or changes to v1 scores.

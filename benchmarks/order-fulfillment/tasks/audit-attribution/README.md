# A2 · Actor and source attribution

[Product request](task.md) · [Issue #435](https://github.com/cohesivesystems/cohesive-evals/issues/435) · [HTTP checks](activity_checks.py) · [Runner](qualify_activity.py)

Start each [A1](../audit-history/README.md) reference, grant one unit, then upgrade that application's data in place. Keep public history unchanged. An authenticated activity reader sees the old edit without an identity. New actions carry the actor, origin, operation and an opaque ID. The Cohesive references use [SDK #1140](https://github.com/cohesivesystems/cohesive/pull/1140) at [845e9890](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-845e9890).

| Reference | Capture | Activity read |
|---|---|---|
| [Conventional PostgreSQL](conventional/application.patch) | [Set the action](conventional/Activity.cs) inside the order transaction. Extend order history and install a [stock trigger](conventional/migrate.sql). | Read the two histories and render entries in the application. |
| [Cohesive PostgreSQL](cohesive/postgres.patch) | Enrich the request context once. Pass it through both transitions. The SDK adds the metadata column and captures the action under the transaction. | [The same typed reader](cohesive/Activity.cs) serves both entities. |
| [Cohesive Cosmos](cohesive/cosmos.patch) | Use the same runtime declarations and context. Enlist both snapshots and both replacements in the existing single-partition batch. | Use the same reader and endpoint code as PostgreSQL. |

The [fixture](fixture/ActivityFixture.cs) resolves random opaque credentials into claims for two operators and one automated client. These claims identify the caller. The inherited local service grant still controls access to the fixture partition. This test covers direct lifecycle commands, without delegating caller identity to deferred work. It assumes trusted database writers and an application that enforces access to activity.

## What the grader checks

- Reject missing and invalid credentials. Send misleading headers and JSON fields on valid requests.
- Preserve a pre-upgrade release. Reapplying a hold clears its allowance, so the first hold is an edit. Only the repeated hold is a no-op.
- Check exact summaries and attribution for the hold, release, automated shipment and cancellation. Compare the complete stock entry to the cancellation's original ID. Require distinct IDs across actions.
- Abort a second cancellation at commit. PostgreSQL uses a deferred fault witnessed by a sequence. Cosmos requires a conflict on the last operation. Clear the prior witness before each attempt because the test host persists across container changes. Read both histories and balances, restart, retry under a different actor, then replay as the automated client.
- Restore fresh fixtures for the earlier history checks and five cancellation schedules. The races exercise the inherited balance contract. Attribution checks use a controlled serial schedule.

## Results

| Reference | Activity checkpoints | Distinct actions | Earlier history | Cancellation observations | Deliberate defects detected |
|---|---:|---:|---:|---:|---:|
| [Conventional PostgreSQL](conventional-results.json) | 12 | 5 | 15 | 310 | 3/3 |
| [Cohesive PostgreSQL](postgres-results.json) | 12 | 5 | 15 | 310 | 3/3 |
| [Cohesive Cosmos](cosmos-results.json) | 12 | 5 | 15 | 310 | 3/3 |

The three controls trust a forged actor (`hold/attribution`), invent an identity on the A1 edit (`prior/order`) or split the stock credit from its cancellation (`cancel/stock`). Only the named behavioral failure counts. These are development references. No author sessions, performance comparison or v1 score changes.

During development a logical PostgreSQL restore reused a transaction ID and collided with the previous edit. The corrected A1 and A2 SDKs pair it with a transaction-local UUID. The first Cosmos fixture attempted to copy binaries from a private temporary filesystem. The runner now streams the compiled A1 directory from the build container. An early attribution control used an invalid empty ID, which failed validation before reaching the intended check. The final control supplies a well-formed invented ID.

## Reproduce

Use the [A1 prerequisites](../audit-history/README.md#reproduce). From the repository root run

```sh
export PYTHONPATH="$PWD"
tasks=benchmarks/order-fulfillment/tasks
scratch=$(mktemp -d)
python3.11 "$tasks/build.py" "$scratch/pair"
gh release download eval-sdk-147e7120 --repo cohesivesystems/cohesive --dir "$scratch/previous"
gh release download eval-sdk-845e9890 --repo cohesivesystems/cohesive --dir "$scratch/current"
for store in conventional postgres cosmos
do
    python3.11 "$tasks/audit-attribution/qualify_activity.py" "$scratch/pair" "$scratch/$store" \
        --store "$store" --prior-sdk "$scratch/previous" --sdk "$scratch/current"
done
```

The PostgreSQL archives contain the committed A1 edit. Cosmos uses the opening fixture to seed a fresh emulator for each variant, then runs the old binary on that container before upgrading. Archive hashes can vary across runs. Compare pinned inputs, checkpoints, schedules and assertions. Credentials and generated action IDs are excluded from the reports.

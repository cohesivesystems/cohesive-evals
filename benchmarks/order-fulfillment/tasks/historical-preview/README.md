# H5 · Preview shipping from a past revision

[Product request](task.md) · [#485](https://github.com/cohesivesystems/cohesive-evals/issues/485) · [Conventional](conventional/OrderPreview.cs) · [Cohesive](cohesive/OrderPreview.cs)

The live order was cancelled at revision 13. At revision 5 it was packed, on hold
with two units remaining and no allowance. A console operator tries eight steps at
revision 5. Rejected commands leave the branch unchanged.

| Step | Decision | Remaining | Released |
|---|---|---:|---:|
| Ship 1 | Reject | 2 | 0 |
| Release 1 | Accept | 2 | 1 |
| Ship 2 | Reject | 2 | 1 |
| Ship 1 | Accept | 1 | 0 |
| Ship 1 | Reject | 1 | 0 |
| Release 1 | Accept | 1 | 1 |
| Ship 1 | Accept, now shipped | 0 | 0 |
| Release 1 | Reject | 0 | 0 |

## What the applications reuse

Both use the H4 credential fixture, a [shared input and response contract](PreviewContracts.cs)
and the existing shipping view. Each starts a new local order for every preview.

| Concern | Conventional | Cohesive |
|---|---|---|
| Read the starting point | [Extract the existing revision query](conventional/preview.patch) and construct an order from the stored snapshot. | [Share the existing history reader](cohesive/preview.patch) with hold reasons. Supply an identity seed. The SDK restores the audited fields at the selected revision. |
| Decide and advance | Call the same Stateless-backed `Order.Apply` as live commands. A null decision preserves the previous order. | Register the two production transitions with `history.Simulation`. Project the returned trace into shipping decisions. |

[The original reference](https://github.com/cohesivesystems/cohesive-evals/blob/136618e09db7bf67fd7a06a42aa943a34b7f68b0/benchmarks/order-fulfillment/tasks/historical-preview/cohesive/OrderPreview.cs)
reconstructed the record and dispatched commands itself. [SDK #1177](https://github.com/cohesivesystems/cohesive/pull/1177)
now checks that the transitions and machine use audited fields, reconstructs the
visible state and runs the plan with current rules. The app still authorizes the
read, validates quantities and chooses which commands and result fields to expose.
The private note is unavailable. This is a single-order preview, with no
workflow scheduler, external partner or need to simulate time.

## Qualification

[The checker](preview_checks.py) uses the [release oracle](../../../../cohesive_evals/oracles/release.py)
with literal historical balances. [The runner](qualify_preview.py) also restores the
original H4 application independently at each branch point. It replays the prefix from
revision 5 and executes the alternative through the real command endpoints. Every
response and persisted shipping read must agree with the ledger.

- Eight disposable branches per reference cover 24 steps at revisions 5 and 7–13.
  Opening revision 0 adds two ledger-only steps because the H4 dump starts at 5.
- Run the same checks on a fresh host and an instrumented one, each with its own
  restored copy of the cancelled order. Repeat revision 5 to detect shared state.
  Exercise invalid plans, missing revisions and console authorization.
- Hash all application rows and PostgreSQL row versions. [Statement triggers](fixture/writes.sql)
  advance a sequence even if a write rolls back. A disconnected network contains
  the app. A [test-only listener](fixture/HttpWitness.cs) records .NET HTTP request
  starts, including loopback. It does not observe arbitrary native transports.
- Separately compile controls that reset state at each step, make an HTTP request or
  insert a row and roll back. Require the corresponding behavioral failure.
- Rerun H4's mixed-history checks, including the commit fault, restart, repair,
  report rebuild and cancellation. The two separate H3 schedules belong to the
  [H4 qualification](../hold-reasons/README.md).

## Results

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

Each reference passed 26 distinct steps across nine starting revisions. Both passed
the retained H4 checks and caught all three compiled defects. The new run reproduced all original decisions, fork results and isolation checks.
Only the H5 Cohesive host advances its SDK and lock. Both H4 hosts stay pinned. These are reference runs only.

During development an unbound actor in the fork helper and a local variable collision
in the injected write stopped two runs. Neither counted as detection. Both references
were qualified again with the corrected grader.

## Reproduce

Keep the private outputs and environment from [H4](../hold-reasons/README.md#reproduce).
Use two fresh target directories. The H4 Cohesive host uses 8fe6feb3. Download the H5 release separately.

```sh
python3.11 "$tasks/historical-preview/qualify_preview.py" "$scratch/holds-conventional" "$scratch/preview-conventional"
gh release download eval-sdk-59c0d449 --repo cohesivesystems/cohesive --dir "$scratch/preview-sdk"
python3.11 "$tasks/historical-preview/qualify_preview.py" "$scratch/holds-cohesive" "$scratch/preview-cohesive" --sdk "$scratch/preview-sdk"
```

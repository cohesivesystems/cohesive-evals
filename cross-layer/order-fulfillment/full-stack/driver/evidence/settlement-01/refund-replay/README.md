# Retrying a refund with a missing receipt

A processor can issue the refund and lose the reply. Staff see **RefundPending** and press Refund again. The application must recover the original receipt even if it crashes again before the processor comes back.

The [additional check](../../../../settlement/verify_settlement.py) restores the original settlement input and follows the two-crash exercise. After the second crash it holds the processor offline, sends four concurrent refunds, checks four empty 202s, the pending state and the ledger, then kills the app a third time. Recovery must preserve both original processor rows including the keys, source references and receipts.

See the [entity-backed delivery replay](ENTITY-DELIVERY.md) for upgrades from both the original store and the [SQL worker](DISPATCH.md) with payments in flight.

[Portable request effects](EFFECTS.md) reuse the receipt guard for offline inspection and work selection. The report includes the six upgrade results and a submitted test that missed its deadline once.

[Pinned delivery claims](RECOVERY.md) separate processor requests from committed movements and compare changing the key before and after the SDK fix.

## Results

The [recorded results](results.json) show one capture and one linked refund after 20 concurrent submissions in five groups, four of them during the refund outage. The conventional, Cohesive and Cohesive + MCP applications all recovered. So did the separate [atomic admission replay](../atomic-replay/README.md). Its transaction covers local admission. The existing worker still resolves the processor receipt asynchronously.

The conventional tree was unchanged. Both Cohesive trees received only SDK and lock updates. The atomic copy adds the same reviewed admission patch to the upgraded MCP tree. No new authoring session ran. The [original grades and budgets](../README.md) stand.

- The two-crash, 64-replay, prior payment, submitted-test and 3,452-observation lifecycle results matched each original. All five atomic authorization cases matched too.
- The independent model explored 24 states and 192 edges, ran 64 seeded schedules of 32 steps and caught three model defects. These checks cover a bounded model. The application evidence comes from the process kills and the independent processor ledger.
- Concurrent restores produced search readiness failures and Docker reported an Elasticsearch out-of-memory event. The affected runs received setup classifications and passed on separate restores with unchanged deadlines.

## Why add a check?

In a disposable conventional copy, the [one-line defect](rotate-key.patch) replaces the refund key when capture has been confirmed but refund has not. It passed the original two-crash exercise and all 64 seeded replays. The new check failed at `recovered-retry-ledger`. The [processor ledger](control.json) shows two different refund keys and receipts for one capture.

## Reproduce

Follow the [settlement rebuild](../../../../settlement/README.md#reproduce) through the frozen submissions. Retain its environment and run serially with Docker, .NET and GitHub release access.

```sh
trial=$(mktemp -d)
python3.13 "$d/refund_replay.py" "$trial" --prepare "$output"
python3.13 "$d/refund_replay.py" "$trial" --pending
python3.13 "$d/refund_replay.py" "$trial" --target recovery --controls
```

The [driver](../../../refund_replay.py) verifies release manifests, applies each patch and relocks both projects in fresh copies. Each target runs against every earlier worker at both crash points. Use `--target dispatch`, `--target entity` or `--target effects` for the historical matrices. The revised grader runs the replacement's declared migration before startup. Older archived runs switched binaries against an already compatible schema.

Each grade has a sibling `.attempts.json` with the processor's calls before the swap and in total. A movement is a committed effect. A retry that the processor deduplicates still counts as a POST. A setup or build error cannot qualify a control.

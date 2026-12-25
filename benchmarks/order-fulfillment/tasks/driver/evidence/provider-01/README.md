# Provider request discovery and durable admission

Repeat just the payment stage of [integrations-01](../integrations-01) with its original Cohesive + MCP checkpoint, dispatch, provider ledger, database, search archive and application SDK. Change only the [MCP server](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-341d92b5). One fresh session has the same 60,000 growth tokens and 45 minutes. Check discovery of typed refusals, implementation choice, recovery of both decisions and retained behavior. A single repeat cannot attribute any change to the tool.

Separately, try durable admission as a maintainer edit on the frozen code-only submission. Keep it outside the timed comparison.

## Did the author find the typed binding?

Yes. The [new trace](payment/cohesive-mcp/session/events.jsonl.gz) starts its MCP calls with `learn(topic="provider-requests")` and later looks up `BindIdempotentJson`. The first call preceded `workspace`, so the workspace index alone cannot explain discovery. The [renderer example](https://github.com/cohesivesystems/cohesive/blob/341d92b5/eng/examples/provider-requests/Program.cs) shows a refusal on submission and on lookup. The submission used both paths, explicitly checked the decline code and still owned the key, storage and polling.

| Payment author | Recovery | Input growth | Output | Charged | MCP calls |
|---|---|---:|---:|---:|---:|
| [Original MCP](../integrations-01/payment/cohesive-mcp/session/submission.patch) | Handwritten HTTP | 48,249 | 13,233 | 61,482 | 8 |
| [Fresh MCP](payment/cohesive-mcp/session/submission.patch) | Typed accepted and rejected decisions | 48,812 | 12,237 | 61,049 | 10 |

Both stopped at the first usage update above the budget. The repeat spent 996 fewer output tokens and 563 more on input growth. The 433-token difference gives little evidence about cost. Both applications used bfed4d41. The [new server](mcp.json) was built on top of the publication branch, before the durable request adapter was added. The [dispatch](payment/cohesive-mcp/session/dispatch.json) matches the original byte for byte.

## What did the adapter remove?

The [separate replay](payment/cohesive/adapter/submission.patch) starts from the completed [code-only payment submission](../integrations-01/payment/cohesive/session/submission.patch). It upgrades the full [package set](sdk.json), including the earlier publication changes, and binds one keyed request with `PersistInPostgres`. No author had this adapter in the timed sessions.

- The application keeps the HTTP contract, order and reservation checks, processor contract and mapping to Authorized or Declined. A completed reservation is permanent here, so checking eligibility before admission is safe. A revocable reservation would need coordination with admission.
- The SDK owns key allocation, same-input replay, conflict detection, leases, retry, result storage and worker shutdown. Provider deduplication must outlast retries. The application must still plan retention and monitor persistent failures.
- The diff removes the 84-line worker and 20-line migration. The payment service goes from 119 to 71 lines and startup adds four net lines. That is 148 fewer application C# and SQL lines in this edit, excluding project files and locks. The SDK now carries the reusable code. This comparison says nothing about time to author it or throughput.
- The starting database predates payment. No migration of already-admitted payments was tested. Both variants preserve the original reservation and earlier warehouse state.

## Checks

Both passed the [independent checks](report.json), submitted suites and earlier warehouse reassignment. The main fault races 16 requests. A second run loses a committed decline, restarts twice and retains revision 1. Each wire workload spans six orders, 64 commands and four restart groups with two approvals and four declines. Each retained lifecycle check compares 3,452 observations.

The [original SDK](payment/cohesive-mcp/simulation.json) and [upgraded SDK](payment/cohesive/simulation.json) also ran the same independent Assurance and Simulation models. Reservation explored 12 states and 108 edges, payment 22 states and 198 edges. Both ran 64 deterministic schedules of 32 steps and detected the planted defect. These results apply to the bounded models. The crash and wire checks exercise the applications.

## Reproduce

Use the [previous setup](../integrations-01/REPRODUCE.md) for the Python path, checkpoint and three feeds. Download the [SDK release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-requests-b096bceb) into a fourth directory named by `provider`. Use a fresh output directory.

```sh
python3.13 "$d/warehouse_replay.py" /tmp/providers.json --providers
diff -u "$d/evidence/provider-01/report.json" /tmp/providers.json
python3.13 "$d/warehouse_replay.py" /tmp/rebuilt.json --providers \
  --rebuild "$ranked" "$elastic" "$output" --integration-feed "$integrations" --provider-feed "$provider"
```

For each of `cohesive-mcp` and `cohesive`, run the previous payment grading example with the work directory changed to `output / "provider-01" / arm`. Keep the original payment input and migration arguments. Use the recorded submitted commands for each new variant. Run the two independent protocol programs with the package version in that variant's project. The report audit reads recorded grades and recomputes the meter. Rebuilding also verifies the SDK package hashes.

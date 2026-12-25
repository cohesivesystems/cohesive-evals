# SDK delivery after the session

[SDK `00c46d9c`](https://github.com/cohesivesystems/cohesive/pull/773) registers both effects with the [submitted transitions](../cohesive-mcp/submission.patch) intact. This is a maintainer replay of the MCP application. Both original submissions, tool versions and grades remain frozen. It measures feasibility. Whether an author would discover this path remains open.

## Registration and delivery

On the original SDK, the [probe](../compatibility/Program.cs) rejected the comparison between state and receipt. After upgrading only the packages and locks, that probe reached its “Recheck mixed state and receipt guard support” sentinel. The [positive assertion](probe.patch) now [confirms registration](registration.txt) and counts the three conditions that can be evaluated before sending.

| When | Refund requirements |
| --- | --- |
| Select work | Refund requested, capture reference present, refund reference empty |
| Record the receipt | Rerun the full transition, including matching the capture reference and requiring a nonempty refund reference |

The [application change](delivery.patch) replaces the polling loop, pending query, retry SQL and receipt writes with two request effects and a hosted PostgreSQL worker. The app still declares the keys, processor routes, request and response mapping, and migration. The predecessor used the same selectors, so the migration can pin outstanding keys with the SDK backfill.

The fixture returns only a reference. On submission and lookup the app uses the original request's capture reference if the processor omits it, preserving any explicit echo. This depends on immutable input and provider deduplication by key. A missing echo cannot prove the provider used the intended capture.

## Checks

| Fresh restore | Result |
| --- | --- |
| [Two crashes](results/grade.json) and [three crashes](results/pending.json) | One capture and one refund in each. The latter included four pending retries and 20 racing requests. |
| Switch after [capture](results/upgrade-capture.attempts.json) or [refund](results/upgrade-refund.attempts.json) committed with the reply lost | The original worker submitted the operation. The SDK recovered it by key. One POST per operation across each upgrade. |
| [Wrong capture](wrong-source.patch) on refund lookup | [Pending](results/wrong-source.json). [Inspection](results/wrong-source.attempts.json) showed a parked eligible row with the original key still matching. No second refund POST. |
| [Wire replay](results/wire.json), [lifecycle](results/retained-offline.json), [payment](results/retained-payment.json), [submitted checks](results/submitted-tests.json) | 64 replays over four restarts, 3,452 offline observations and all retained checks passed. |

The control changes the projected receipt after the processor has committed. It tests local rejection and operator visibility. It cannot undo the remote refund.

During development the submitted processor timed out twice waiting for capture. Its HTTP stub requires Content-Length and rejected streaming requests before recording them. Reusing the application's existing `PartnerJsonContentHandler` on the processor client fixed this. We reran the checks with the original five-second deadline.

## Reproduce

Start with the [indexed rebuild](../../../../settlement/README.md#passive-capability-index) and its environment. The [pin](release.json) identifies the SDK manifest and every source tree.

```sh
feed=$(mktemp -d)
gh release download eval-receipt-guards-00c46d9c -R cohesivesystems/cohesive -D "$feed"
trial="$rebuilt/receipt-replay"
python3.13 "$f/settlement/discovery_pair.py" delivery --qualify \
  "$rebuilt/submitted/cohesive-mcp" "$feed" "$trial"
python3.13 "$f/remainder/offline_release.py" "$trial/delivery" cohesive-mcp "$trial/results/retained-offline.json"
```

Omit `--qualify` for reconstruction and the registration check alone. The flag adds the six processor scenarios. For payment and the submitted commands use the [retained checks](../../../../settlement/README.md#shared-sdk-discovery) with `$trial/delivery` on fresh restores. The indexed audit also checks archived replay results without altering the original report.

# SDK delivery on the frozen settlement models

Both submitted models can now use SDK delivery. Neither author used it in the original sessions. This replay changes no author grades.

| [Registration probe](../compatibility/Program.cs) | Authoring SDK `00c46d9c` | [Published SDK `8ffeb203`](https://github.com/cohesivesystems/cohesive/releases/tag/eval-idempotent-receipts-8ffeb203) |
| --- | --- | --- |
| CLI | [Both registered](../compatibility/cohesive.txt) | Both registered |
| CLI + MCP | [Both rejected](../compatibility/cohesive-mcp.txt) | Both registered |

The probe runs before the worker swap. Both upgrades preserve every C# file and produce the [same output](../compatibility/cohesive.txt), one state condition for capture and three for refund. The MCP model allows an empty field or the same receipt. [Cohesive #773](https://github.com/cohesivesystems/cohesive/pull/773) recognizes this exact pair. Dispatch requires an empty field. Completion still checks the whole transition.

## What changed in the replay

The [shared binding](shared.patch) declares two keyed requests, connects the original transitions to both HTTP operations and starts the hosted worker. The [CLI](cohesive.patch) and [MCP](cohesive-mcp.patch) edits reuse each model’s own entity and mapping, install delivery columns and remove the SQL selection and custom worker. The old and new workers use the same key fields. Startup pins outstanding keys before dispatch.

## Results per arm

Both [CLI](cohesive/) and [MCP](cohesive-mcp/) copies passed the two-crash and three-crash schedules, 64 seeded replays with four restarts, 3,452 offline observations, retained payment checks and the authors’ submitted tests.

Each upgrade starts the frozen worker, loses a committed reply, then starts its SDK replacement on the same database. Counts below are cumulative lookups for the affected operation. Each run had exactly **one capture POST and one refund POST**, with two ledger entries.

| Lost reply | CLI lookups before → total | MCP lookups before → total |
| --- | --- | --- |
| Capture | [1 → 3](cohesive/upgrade-capture.attempts.json) | [1 → 3](cohesive-mcp/upgrade-capture.attempts.json) |
| Refund | [1 → 4](cohesive/upgrade-refund.attempts.json) | [1 → 4](cohesive-mcp/upgrade-refund.attempts.json) |

[Disabling only the refund binding](without-refund.patch) failed at `commit-refunds` in both copies. Each recorded one capture and zero refund calls. The observed counts apply to these schedules only.

## Reproduce

Start with `fresh` from the [frozen rebuild](../../../../settlement/README.md#receipt-guard-discovery-repeat). Use a separate SDK package directory. The [manifest and tree hashes](release.json) pin the inputs and every variant.

```sh
feed=$(mktemp -d)
out=$(mktemp -d)
gh release download eval-idempotent-receipts-8ffeb203 -R cohesivesystems/cohesive -D "$feed"
for arm in cohesive cohesive-mcp; do
  python3.13 "$f/settlement/discovery_pair.py" replay "$arm" \
    "$fresh/submitted/$arm" "$feed" "$out/$arm" --qualify
done
```

Omit `--qualify` to stop after registration and reconstruction. The flag adds the crash, wire, upgrade and disabled-route checks. Run the retained and submitted checks separately on each `$out/$arm/delivery` copy using the shared MCP payment checkpoint.

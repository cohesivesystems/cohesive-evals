# Ranked picking with the typed stock SDK

**Status — inputs pinned, no fresh author results.** The [typed replay](../growth-08/typed-replay/README.md) established that the SDK can express the query. This unscored trial asks whether a fresh author uses it when given the [same neutral request](../growth-08/ranked-task.md). Neither the replay nor prior submissions enter the workspaces.

## Trial design

Run one independent turn each for conventional C#, Cohesive, and Cohesive with semantic MCP. Retain the starting databases, source, verification scaffold, model (gpt-6.2-sol), controller (0.169.0), 60,000 growth tokens and 45-minute deadline from [growth-08](../growth-08/README.md). Do not repair or prompt a stopped author. Compare each arm with its own earlier submission. A single turn per condition cannot establish an average treatment effect.

Both native arms move from c9dccdfb to [1271e64a](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-1271e64a). Only package bytes, references, lockfiles and two package versions in the starter example change in the writable trees. The private exporter uses the new SDK. The host keeps the [189ddd1b server](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-189ddd1b), including its grouped telemetry example. [Pins](pins.json) cover the dispatches, execution server, exporter, MCP assets and launch options.

The new Cohesive.Relations package README includes a “Grouped stock coverage” section showing a compound location/SKU key, a missing-row fallback and grouped Sum and All. Both native authors can read it. The comparison measures the released SDK including documentation. It cannot isolate compiler support from documentation.

## Review before any repair

For each frozen solution, link the relevant submitted code and record where each decision executes. Distinguish handwritten SQL (including views), typed relations translated to PostgreSQL, and client-side logic.

| Decision | Evidence to inspect |
|---|---|
| Identify stock | Both location and SKU participate in the lookup. |
| Aggregate demand | Repeated lines for the same order and SKU are summed before stock comparison. |
| Interpret absent stock | A missing stock row contributes zero and cannot silently drop a line. |
| Qualify the ticket | Every SKU is covered and the ticket quantity matches the remaining quantity. |

Report full typed adoption only when the submitted execution path expresses all four decisions in typed relations. Record partial use separately, including a typed reader over a SQL view. Trace package documentation reads, MCP topic responses, attempted APIs, diagnostics and any change of approach. Report unobserved exposure as unknown. Do not infer that a tool response led to a particular design. Keep adoption separate from the independent product grade. A correct SQL solution earns full behavioral credit.

## Preparation and dispatch

Use the [budget-02 ready tree and Linux execution server](../budget-02/REPRODUCE.md#rebuild-the-workspaces) and [pinned author image](../environment-01/REPRODUCE.md) on a Docker host. Set READY and BINARY to the corresponding absolute paths. Run from the repository root. Preparation fails closed on mismatched releases, starting files, dumps, isolation, example or HTTP checks. Keep the preparation output outside the repository.

```sh
set -eu
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
out=$(mktemp -d)
gh release download eval-sdk-1271e64a -R cohesivesystems/cohesive -D "$out/sdk"
gh release download eval-mcp-189ddd1b -R cohesivesystems/cohesive -D "$out/server"
python3.13 "$d/growth.py" prepare-ranked-sdk "$READY" "$out/sdk" "$out/server" "$BINARY" "$out/ready"
```

After successful preparation, keep the same output directory and use each arm once. The driver checks each dispatch before opening a controller. Only the MCP arm receives the semantic server.

```sh
image=$(jq -r .image "$out/ready/inputs.json")
root="$out/ready/ranked"
for arm in conventional cohesive cohesive-mcp
do
  python3.13 "$d/author_session.py" "$arm" "$root" "$BINARY" "$out/runs/ranked/$arm" \
    "$out/ready/tools/cohesive-mcp" "$out/ready/tools/host-only/cohesive-mcp.json" \
    --stage "$root" --author-image "$image" --growth-budget --dispatch-pins "$d/evidence/growth-09/pins.json"
done
```

Freeze and reconstruct submissions according to the [isolated grading procedure](../budget-02/REPRODUCE.md#replay-a-frozen-submission). Retain the 15 ranked observations, 310 cancellation observations, 3,452 offline comparisons and each author's own test results. Use the original remainder dumps from READY for cancellation. Report setup, build and behavioral failures separately. Keep model usage, stop reason and adoption evidence for incomplete submissions.

## Offline preparation evidence

The .NET 10.0.402 offline restore, starter example and reference exporter passed locally. The pinned MCP server exposed nine tools, returned the original 4,037-character external PostgreSQL example with the expected digest, and validated all 102 documents in the reference export. All three dry dispatches matched the pinned hashes with the controller intercepted before inference. Modified task, database, native source and conventional source were rejected. Docker access failed at the first isolated build. Cold workspace qualification, live database checks and fresh turns remain pending.

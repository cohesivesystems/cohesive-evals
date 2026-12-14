# Cancellation after SDK discovery improvements

**All three turns finished below 60k.** All three authors supplied instructions and passing suites. All patches reconstructed exactly and passed 310 primary checks, forced rollback with restart and duplicate retry, and 3,452 inherited lifecycle comparisons. [Report](report.json) · [Prior report](../growth-01/report.json)

| Arm | Charge #153 → repeat | Input growth | Output | Seconds | Shell / MCP calls |
|---|---:|---:|---:|---:|---:|
| Conventional | 28,861 → 29,280 | 15,969 → 18,441 | 12,892 → 10,839 | 299 → 244 | 20 / 0 → 17 / 0 |
| Cohesive | 46,192 → 43,352 | 32,324 → 29,421 | 13,868 → 13,931 | 331 → 313 | 22 / 0 → 17 / 0 |
| Cohesive + MCP | 59,128 → 56,495 | 38,749 → 41,625 | 20,379 → 14,870 | 473 → 349 | 34 / 8 → 24 / 7 |

**Supplementary eligibility.** Both native arms passed all 18 checks. Conventional stopped at [unpacked/balance](remainder/conventional/eligibility-recheck.json) on two clean restores. Its read logic excludes Submitted after unpack, returning 409. The verifier expects 200 for a single reservation even though cancellation itself must return 409. The [packet](../../../remainder/task.md) mentions packed orders in its rollout scope. Clarify the GET rule before scoring. Leave this run and its grade intact.

## What the agents found

- Cohesive opened the packaged PostgreSQL guide after two XML searches. It used the existing inventory Release transition and a repeatable-read transaction with serialization retries.
- MCP requested all three guides, then checked the balance query, cancellation transition and submission process individually. Each returned under 850 text characters. The repeat still used two shell commands returning XML members. Its code used a repeat edge, NoChange and an Applied check before issuing a credit. Both native suites exercised Assurance and Simulation.
- MCP output fell by 5,509 tokens while input growth rose by 2,876. The agent asked for 100 workspace entries at once. The response contained 35,115 text characters, and the following usage update (22) added 13,542 input tokens. Usage boundaries do not isolate the precise cost of a single tool.

Discovery evidence lists one-based transcript lines. A guide heading in command output counts as exposure. A file listing alone does not. XML counts use returned member tags. Topic and scoped check entries require a completed MCP call. The repeat measures the combined SDK and exporter changes with different author decisions. It does not isolate a token saving from the guides.

## Post-session workspace comparison

Replayed the [recorded MCP request](remainder/cohesive-mcp/events.jsonl.gz) with the original server and
[compact server](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-3c4931c8) on export
`46d3b2ad4b4d5b50606e7014098e55637e90c38322b2b084ddb6975d54011775`.
The original `workspace({"limit":100})` text matched the archive exactly. The second page is an additional check.

| MCP text characters | Original | Compact |
|---|---:|---:|
| First 100 definitions | 35,115 | 14,449 |
| Remaining 29 | 12,008 | 5,191 |

Both servers returned the same ordered IDs and kinds, snapshot, freshness, limitations and pagination.
The compact listing omits display names, sources and individual fingerprints. Use `resolve` or `inspect` for those.
The [query admission check](admission.json) produced identical output. The measured reduction is in response
text only. The original sessions, SDK pins and token charges are unchanged.

## Fixed before dispatch

Repeat only [cancellation](../../../remainder/task.md) from [#153](https://github.com/cohesivesystems/cohesive-evals/pull/153). One concurrent batch with one fresh gpt-6.2-sol session per arm, Codex CLI 0.169.0, the same restored databases, image, test starter, task, guidance and 45-minute or 60,000 growth-token stop. Preserve the first patch without repairs. No prior solutions or grades enter the workspaces.

The [new SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-d819b591) includes focused guides in NuGet and MCP. The MCP arm can check a single definition. Its host now exports QueryModel.Definition, including declarations added during authoring. The shared offline example changes only its two package versions. The conventional start is unchanged.

Compare actual guide and MCP use, positive input growth, output, elapsed time, stops, instructions and clean suite results. Keep the independent 310 cancellation observations, 18 eligibility checks, rollback and recovery, and 3,452 inherited lifecycle comparisons. Record any setup or build failure separately. One fresh repetition per arm can reveal friction but cannot establish a causal effect.

## Reproduce

The trial was pinned at `030df00`. From the repo root, audit both reports without launching any models.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
python3.13 "$d/growth.py" report /tmp/growth-01.json
cmp /tmp/growth-01.json "$d/evidence/growth-01/report.json"
python3.13 "$d/growth.py" --repeat report /tmp/growth-02.json
cmp /tmp/growth-02.json "$d/evidence/growth-02/report.json"
```

Use the [original preparation and dispatch instructions](../growth-01/README.md#reproduce) with the budget-02 ready tree, the original prepared image and the following replacements. Run only `stage=remainder` and keep the same three arms.

```sh
scratch=$(mktemp -d)
gh release download eval-sdk-d819b591 -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$d/growth.py" --repeat prepare "$ready" "$scratch/feed" "$scratch/ready"
cmp "$scratch/ready/inputs.json" "$d/evidence/growth-02/inputs.json"
```

Apply the stored patches to fresh copies and use the [original grading process](../growth-01/README.md#reproduce) with each repeat's migration arguments and submitted commands. The conventional control also reproduced the eligibility failure on automatic startup migration alone.

### Query discovery regression

Use a disposable copy of the new prepared MCP application. Apply only the application source from the frozen #153 MCP submission. Keep this copy outside the author workspaces. The [admission check](admission.json) uses the real stdio server to load the three topics and resolve, inspect and validate one previously missing query.

```sh
tools="$scratch/ready/tools"
cp -R "$scratch/ready/remainder/cohesive-mcp/work" "$scratch/regression"
patch="$PWD/$d/evidence/growth-01/remainder/cohesive-mcp/submission.patch"
(cd "$scratch/regression" && git apply --no-index --include='src/*' "$patch")
python3.13 "$d/refresh.py" "$scratch/regression" "$tools/cohesive-mcp" \
  "$scratch/export" "$tools/host-only/cohesive-mcp.json" "$scratch/launch.json"
dotnet build "$d/../mcp/Admission" -p:RestoreLockedMode=true
dotnet "$d/../mcp/Admission/bin/Debug/net10.0/Admission.dll" \
  "$scratch/regression" "$scratch/launch.json" --query fulfillment/reservation-balance
```

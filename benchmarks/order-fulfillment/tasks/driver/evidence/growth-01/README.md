# Growth-budget rehearsal

**All six turns finished within budget.** Every frozen patch reconstructed exactly, included upgrade and test instructions, and passed independent checks and its own suite on a clean restore. [Audit report](report.json)

| Task | Arm | Growth charge | Uncached + output | Output | Seconds | Shell / MCP |
|---|---|---:|---:|---:|---:|---:|
| Cancel remainder | Conventional | 28,861 | 67,904 | 12,892 | 299 | 20 / 0 |
| Cancel remainder | Cohesive | 46,192 | 52,549 | 13,868 | 331 | 22 / 0 |
| Cancel remainder | Cohesive + MCP | 59,128 | 77,840 | 20,379 | 473 | 34 / 8 |
| Ranked picking | Conventional | 19,543 | 38,489 | 6,619 | 162 | 13 / 0 |
| Ranked picking | Cohesive | 20,019 | 26,723 | 5,784 | 140 | 13 / 0 |
| Ranked picking | Cohesive + MCP | 25,534 | 41,084 | 5,993 | 143 | 16 / 5 |

**Keep 60k growth for repeated calibration.** Replaying the previous 60k uncached-plus-output rule on these traces crosses during cancellation at update 12 of 19 for conventional and 32 of 43 for MCP. That tells us when the controller would have stopped. It cannot tell us whether the partial patches would have passed. MCP finished with just 872 tokens left. One turn per cell gives little evidence about how often the cap will bind.

- Cancellation passed 310 observations per arm. All three also passed 18 eligibility checks and recovered from an injected commit failure. Available inventory stayed at seven after restart and reached nine after retry and duplicate delivery.
- Picking passed 15 checks per arm on 120 orders, plus the 310 retained cancellation observations. Conventional used inline SQL. Both Cohesive submissions used regular PostgreSQL views. All three sorted eligible rows in .NET before taking 50. This run does not measure Cohesive Relations or large-scale query performance.
- Each patch passed 3,452 offline comparisons on inherited lifecycle behavior. All four Cohesive submissions also exercised Assurance and Simulation in their own tests.

## Pinned before dispatch

Inputs were committed at `93e823d`. One fresh gpt-6.2-sol turn per arm on [cancellation](../../../remainder/task.md), then one per arm on [ranked picking](../../../ranked/task.md). Run the three arms concurrently within each task. Use independent qualified starts from budget-02, Codex CLI 0.169.0 and the [pinned inputs](inputs.json). Both Cohesive arms have identical sources, [example](COHESIVE-EXAMPLE.md) and [SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-138e3588). Only the MCP arm has semantic tools. All arms get the prepared test project.

Stop at 45 minutes or the first update reaching 60,000. Count all output plus positive growth in each input over the previous input and output combined. Opening input is free. Record overshoot, uncached and gross usage, tool calls, instructions and elapsed time. No repairs or extra turns.

Freeze and reconstruct each patch. Grade 310 cancellation observations or 14 complete ranked pages and one carried-ledger check with 310 retained cancellation observations, plus 3,452 inherited offline comparisons per arm. Record clean submitted-test runs separately. Distinguish setup, build and behavioral failures. These six sessions calibrate the budget. Changes in the SDK and guide prevent attributing differences from earlier sessions solely to the meter.

## Reproduce

From the repository root, audit the six stored runs without calling a model or running participant code.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
python3.13 "$d/growth.py" report /tmp/growth-01.json
cmp /tmp/growth-01.json "$d/evidence/growth-01/report.json"
```

For a new trial, start from the [budget-02 ready tree and execution server](../budget-02/REPRODUCE.md) and the [prepared author image](../environment-01/REPRODUCE.md). Use the original image ID for exact reproduction. Set `ready` and `binary` to the corresponding absolute paths. Keep the original tree unchanged.

```sh
scratch=$(mktemp -d)
gh release download eval-sdk-138e3588 -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$d/growth.py" prepare "$ready" "$scratch/feed" "$scratch/ready"
cmp "$scratch/ready/inputs.json" "$d/evidence/growth-01/inputs.json"
image=$(jq -r .image "$scratch/ready/inputs.json")
# Set stage to remainder or ranked and arm to conventional, cohesive or cohesive-mcp.
root="$scratch/ready/$stage"
python3.13 "$d/author_session.py" "$arm" "$root" "$binary" "$scratch/runs/$stage/$arm" \
  "$scratch/ready/tools/cohesive-mcp" "$scratch/ready/tools/host-only/cohesive-mcp.json" \
  --stage "$root" --author-image "$image" --growth-budget
```

To regrade, apply each frozen patch to a fresh copy of its prepared source. Follow the [isolated grading instructions](../budget-02/REPRODUCE.md#replay-a-frozen-submission) using this trial's `migration-args.json` for each application. Resolve any SQL file relative to the submitted source. Run the commands in `submitted-tests.json` on a separate clean restore in the prepared image. Use the reference cancellation migration for retained checks on the ranked Cohesive applications.

For the supplementary cancellation controls, apply the recorded migration twice to a fresh original database, then dump it. Supply that archive and its SHA-256 in a new checkpoint to [eligibility.verify](../../../remainder/eligibility.py) and [rollback.verify](../../../remainder/rollback.py) separately. Both helpers restore their own copy.

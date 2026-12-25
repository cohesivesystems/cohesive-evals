# Where did the authoring budget go?

**Start with the shared environment.** All 75 sessions tried to use `rg` and found it missing. In 57 sessions at least one shell command ended successfully despite reporting a missing program. All nine calibration sessions hit an offline restore failure for `Microsoft.Extensions.Logging.Abstractions`. Count diagnostics even when the last command in a script succeeds.

[Sessions](sessions.csv) · [Estimated phases](phases.csv) · [MCP calls](mcp.csv) · [Reviewed event lines](review.json) · [Method](#how-to-read-the-tables)

## Two different explanations for the token gaps

The six [fixed-SDK trials](../budget-02/README.md) used the same meter. Each row below adds up to the observed count. The first two columns of numbers are sensitive to cache reuse. Growth measures how much the input expanded beyond the preceding input and output.

| Task | Arm | Initial uncached | Later prefix gap | Input growth | Output | Counted |
|---|---|---:|---:|---:|---:|---:|
| Cancellation | Conventional | 4,733 | 5,688 | 13,155 | 9,433 | 33,009 |
| | Cohesive | 4,733 | 11,200 | 30,773 | 13,416 | 60,122 |
| | Cohesive + MCP | 4,837 | 14,427 | 37,739 | 6,412 | 63,415 |
| Ranked picking | Conventional | 4,657 | 7,774 | 12,692 | 7,519 | 32,642 |
| | Cohesive | 1,329 | 30,894 | 19,592 | 8,806 | 60,621 |
| | Cohesive + MCP | 11,161 | 6,992 | 17,496 | 8,011 | 43,660 |

- **Cancellation.** Input growth accounts for 17,618 of the 27,113 extra counted tokens for Cohesive over conventional. Eight SDK discovery commands returned 57,878 characters, including verification docs and reflection output. The MCP session requested 100 workspace entries, received 33,982 characters and also inspected APIs by reflection. Its first confirmed application edit was recorded at 59,995 tokens. It built but lacked a migration and failed at startup.
- **Ranked picking.** Cohesive's later prefix gap exceeded conventional's by 23,120 tokens, partly offset by 3,328 fewer initial uncached tokens. Updates 8 and 19 alone had gaps of 14,424 and 9,874. Counting only growth plus output would leave a difference of 8,187 instead of 27,979 on these observed traces. That sensitivity check cannot predict how a different budget would change behavior. All three passed. The MCP session requested three entries and received 1,260 characters. The tasks differ, so this is no estimate of a page-size effect.

## How far did the agents get?

Each number is the cumulative uncached input plus output at the next reported usage boundary for that event. A shared boundary can cover multiple actions. A dash means the event was unobserved.

| Task | Arm | First app edit | Successful app build | First passing test command | Submitted suite on clean restore |
|---|---|---:|---:|---:|---|
| Partial release | Conventional | 28,981 | 28,981 | 34,237 | Passed |
| | Cohesive | 40,088 | 44,506 | — | Build failed |
| | Cohesive + MCP | 34,537 | 36,428 | 59,741 | PostgreSQL fixture failed |
| Cancellation | Conventional | 16,448 | 20,883 | 27,602 | Passed |
| | Cohesive | 26,345 | 26,345 | 47,781 | Passed |
| | Cohesive + MCP | 59,995 | 59,995 | — | Missing |
| Ranked picking | Conventional | 16,216 | 21,030 | 26,381 | Passed |
| | Cohesive | 34,963 | 34,963 | 59,054 | Passed |
| | Cohesive + MCP | 28,598 | 28,598 | 39,240 | Passed |

Both Cohesive [partial-release](../../CALIBRATION.md) sessions tried the nonexistent `TransitionDecisionKind.Rejected` and got CS0117. The MCP session recovered enough to pass model checks. The clean database test still failed. A passing command can cover only part of a suite. The independent HTTP grader passed all three applications. Partial release used an earlier SDK.

### What the historical runs can tell us

The 66 historical sessions cover 22 tasks. All hit 100,000 gross tokens within four to six updates. Fifty had empty patches. The 22 historical MCP sessions include 16 that invoked semantic tools, with 22 calls in total. Comparing these early stops with the nine longer trials as if they were complete implementations would bias the comparison. The recorded patch can contain edits whose completion event never arrived before interruption.

## What to test next

1. **Remove shared setup friction first.** Prepare the same basic shell tools and a locked, offline-buildable test project for every arm. Verify each from a cold container. Keep the task, SDK and meter unchanged. Repeat both fixed-SDK tasks with five fresh sessions per arm and vary launch order within each repetition. Compare with fresh unchanged-environment controls.
2. **Isolate SDK discovery.** On the cleaned fixture, vary only access to one short, compiling example of transition outcomes and offline tests. Check time to first test, discovery output, CS0117 and clean suite results. Give conventional authors equivalent guidance when comparing stacks.
3. **Isolate MCP volume.** Within the MCP arm compare the existing tool with a bounded first page and continuation. Record requested and returned size, follow-up lookups and whether the author reached migration and tests. Changing the default alone would leave an explicit request for 100 untouched.

Report per-task completion, clean suite and independent grades alongside median usage, spread and stop counts. Keep interrupted runs in the denominator. These are hypotheses from development traces. One session per cell cannot identify a causal framework effect.

## How to read the tables

The [analyzer](../../transcripts.py) validates the original inventory and both calibration reports, replays the cumulative counters and checks each delta against the controller's last usage. No model, SDK or application runs are required.

```sh
export PYTHONPATH=.
d=cross-layer/order-fulfillment/full-stack/driver
out=$(mktemp -d)
python3 "$d/transcripts.py" "$out" --details
for file in sessions phases mcp; do
  cmp "$out/$file.csv" "$d/evidence/transcripts/$file.csv" || exit 1
done
```

- **Session accounting.** Paths in `sessions.csv` are relative to [full-stack](../../../). Gross tokens equal counted plus cached. For every update after the first, subtract the previous update's individual input plus output from the current input to get growth. Subtract current cached input from that same previous context size to get the prefix gap. Their sum equals current uncached input. This arithmetic cannot distinguish eviction, prompt changes or controller overhead. Neither term is a billing estimate.
- **Review.** Keys in `review.json` identify cohort, request and arm. Numbers are one-based lines in the decompressed transcript. Each completed action has one primary purpose. Orientation covers setup and contracts, domain covers application and database inspection, API covers library discovery, and semantic covers MCP and refresh. Remaining actions cover implementation, build, verification, repair and delivery. Compound commands use the dominant activity. Milestones use confirmed application writes, successful application builds and successful executable test commands with a pass message. A baseline build can precede edits.
- **Estimates.** The optional `intervals.json` lists actions between usage updates. Output and elapsed milliseconds go to the current interval, uncached input to the previous activity whose results may have entered context. The first input stays separate. Multiple purposes share a mixed bucket. Intervals without tools remain unassigned. The logs cannot isolate planning or attach exact model costs to a tool. Times span first event to last usage update, excluding controller startup and teardown.
- **Tool evidence.** Calls and returned characters follow the individual action labels even in mixed intervals. Failed means a failed controller item. Missing tools and compiler or restore diagnostics are separate output matches. Repeated reads cover only explicit read paths identified by the controller, missing many compound shell commands. MCP characters count text content once. A snapshot follow-up explicitly names a previously returned snapshot. Whether the author used the information in code is unknown.

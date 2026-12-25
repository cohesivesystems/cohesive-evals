# How much room does one authoring turn need?

The [cache sensitivity replay](evidence/budget-replay/README.md) compares the original and trial budgets with an opt-in rule for the next rehearsal.

This rehearsal tests whether each arm gets far enough to edit, build and test an upgrade of an existing held order. It uses [partial release](../partial-release/task.md), a known development task. We do not use these runs to rank frameworks or set a final campaign budget.

## Choose a candidate before dispatch

The original rule interrupted at the first usage notification reaching 100,000 total tokens or after 45 minutes. All 66 archived turns hit the token limit in four to six notifications. A repeated prompt could consume the budget even when the model reused cached context.

Counting **input − cached input + output** on the exact same prefixes gives 9,777 to 57,034 tokens, with a median of 22,530. The nearest higher multiple of 10,000 is **60,000**. That gives every archived prefix room to continue. It tells us nothing about how much more work any author would have done. Output already includes reasoning. The controller reports cumulative counters, so we never add consecutive totals together.

[Driver at dispatch](https://github.com/cohesivesystems/cohesive-evals/commit/0cbf57bee9633ad9d449a545e9161ba926b7fd52) pins this candidate for every arm. The same 45-minute deadline applies. The first usage notification at or above the cap triggers interruption. Report any overshoot in full. Using cached input still consumes context and may have a cost. These units measure neither dollars nor fixed compute. Differences in cache reuse can change who benefits.

## Matched partial-release rehearsal

We ran one fresh turn per arm. Conventional ran first, followed by Cohesive and then Cohesive with semantic MCP. Each starts from its original restored database, source and dependency manifest. The two Cohesive applications use the published b38e6b49 SDK and identical files. The model is gpt-6.2-sol with Codex CLI 0.169.0. Only the budget text in each original packet changes. A subsequent run can encounter different cache hits and model decisions. The earlier runs provide context, not paired counterfactual outcomes.

The [baseline](evidence/budget-01/baseline.json) passed the 130 offline paths, restart checks and inventory checks. All three [isolated trees](evidence/budget-01/isolation.json) matched their original manifests. The driver checked the callable semantic tools before each turn. Only completed shell, MCP and file-change events are counted, including commands with nonzero exits. A call rejected before execution may leave no such event.

## What happened

| Arm | Counted / gross tokens | Seconds | Updates | Shell / MCP calls | Original HTTP checks | Submitted tests |
|---|---:|---:|---:|---:|---:|---|
| Conventional | 38,834 / 364,850 | 152.4 | 13 | 12 / 0 | 33/33 | Passed |
| Cohesive | 63,306 / 550,346 | 162.7 | 17 | 19 / 0 | 33/33 | Build failed |
| Cohesive + MCP | 62,567 / 1,311,207 | 249.7 | 27 | 21 / 9 | 33/33 | Model checks passed, PostgreSQL fixture failed |

[Meter report](evidence/budget-01/report.json) · [Conventional](evidence/budget-01/conventional/) · [Cohesive](evidence/budget-01/cohesive/) · [Cohesive + MCP](evidence/budget-01/cohesive-mcp/)

The old threshold was crossed on updates 5, 6 and 5 respectively. All three now submitted changes. Conventional finished with tests and instructions. Both Cohesive sessions were interrupted, with 3,306 and 2,567 counted tokens of overrun. Neither supplied SUBMISSION.md. We found their migration switches in code and used them twice during grading. The HTTP results cover these assisted invocations only.

We applied each patch to its original manifest and verified byte equality against the submission outside bin and obj. We then ran each author's tests in a fresh container. The Cohesive tests reference a nonexistent `TransitionDecisionKind.Rejected`. The MCP suite builds but creates its own orders table with an incompatible key (`postgres.schema.keyMismatch`). The original carried database passes. No test or application was repaired.

**Keep this as a trial budget.** It permits a meaningful first edit in every arm here. It still cuts off verification in two turns, and gross usage varies more than threefold. Record cache hits, elapsed time, gross cost and completion of tests separately. The [fixed-SDK follow-up](evidence/budget-02/README.md) repeats this policy on cancellation and ranked picking. Three of six turns hit the cap, including two with passing tests. Do not raise a single arm's limit to make its tests pass.

## Reproduce

For the exact historical prompts, use the driver at the dispatch commit above. After dispatch we changed the refresh instructions for future runs. The shell had rejected the suggested cleanup command. The MCP participant recovered and the server published a fresh snapshot. Future participants only create a request file. The host removes it once the result is ready.

Prepare [the checkpoint and semantic server](../mcp/README.md) and [isolated participant trees](README.md). Use the original [input hashes](evidence/inputs.json), pinned Linux exec-server and fresh output paths. From the repository root, set `out` to the preparation directory, `binary` to the exec-server and `arm` to the selected condition.

```sh
export PYTHONPATH=.
d=cross-layer/order-fulfillment/full-stack/driver
cmp "$out/authoring/inputs.json" "$d/evidence/inputs.json"
run="$out/runs/$arm"
python3.13 "$d/author_session.py" "$arm" "$out/authoring" "$binary" "$run" \
  "$out/arms/cohesive-mcp" "$out/arms/host-only/cohesive-mcp.json" --calibration-budget
```

For the conventional application pass `--migration-arg=--migrate-only --migration-arg=true` to [the HTTP grader](grade_release.py). For Cohesive use `--migration-arg=--migrate-release-quantity`. For Cohesive with MCP use `--migration-arg=--migrate-release-quantity=true`. These invoke the submitted programs. Finding an undocumented switch is evaluator assistance and cannot satisfy the instructions requirement. Freeze each run with `freeze_session.py` and check that applying its patch reconstructs every submitted file outside bin and obj. The original total-token policy stays the default. The opt-in flag replaces the old wording on release and cancellation and adds the same explanation for ranking.

To audit the stored evidence without running any participant code, use the commands below. The audit checks both stopping policies on every archived prefix, matches fresh dispatches to the originals, verifies database digests and checks the first budget crossing against each transcript. A null crossing means the threshold was never observed.

```sh
PYTHONPATH=. python3.13 "$d/calibration.py" "$d/evidence/budget-01" /tmp/budget-01.json
cmp /tmp/budget-01.json "$d/evidence/budget-01/report.json"
```

## Patch integrity

The conventional submission included a lockfile with no final newline. The previous writer lost Git's end-of-file marker, making the patch unreadable. The writer now records that marker. We refroze the same submitted bytes without a new turn.

Two old nonempty patches also fail `git apply --numstat` as archived, [split warehouses, Cohesive](../split/evidence/cohesive/session/submission.patch) and [lifecycle suite, conventional](../lifecycle-suite/evidence/conventional/session/submission.patch). Appending a newline and Git's missing-newline marker to a disposable copy makes both parse. This alone does not establish exact reconstruction. Keep the originals intact. Neither patch is used to start this calibration.

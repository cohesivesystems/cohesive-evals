# Repeated native durability comparison

[Issue #200](https://github.com/cohesivesystems/cohesive-evals/issues/200) extends the [Effect repeats](../effect-repeat-01) to the other four stacks. The [session table](results.md) links each observation to the submission, recovery grade, native history and submitted suite. [Machine-readable results](sessions.json) include patch hashes, token charges, elapsed time and failed case names.

## Findings

**27 of 30 submissions passed both recovery and native activity checks.** Recovery passed in 27, native activity separation in 29 and the submitted suite in 27. All three passed together in 24. All trials yielded independent grades. The three recovery misses were confined to terminal failure. All 30 passed the eight crash points and the capacity check.

Cohesive, Temporal and Alchemy Domain each passed both independent checks in six of six turns. Effect passed in five and conventional .NET in four. The three misses involved participant-authored fault injection. Cohesive uses an evaluator-owned observer, so these counts alone cannot isolate engine reliability.

### Cohesive SDK use

All six submissions used `MapServiceAcceptedProcess`, `AcceptedProcessIntent.FromRequestId`, `ReadResultOf` and the SDK retention limit of 1,000. The earlier tendency to rebuild admission and result handling did not recur here. All six submitted suites passed. All three Claude turns reached the token limit without submission notes. GPT hit the limit once and included notes on all three turns. The [Claude](cohesive/claude3/submission.patch) and [GPT](cohesive/gpt3/submission.patch) examples also differ in whether the result operation declares a read requirement. Cross-caller access is outside this comparison.

### Where the budget went

[Issue #203](https://github.com/cohesivesystems/cohesive-evals/issues/203) compares each provider with conventional .NET. The [budget breakdown](results.md#budget-breakdown) covers all five stacks. Each number below is a median over three turns.

| Provider | Extra Cohesive uncached input | Difference in opening input | Difference in output | Shell commands, Cohesive / conventional |
| --- | ---: | ---: | ---: | ---: |
| Claude | +26,976 | −47 | −10,128 | 31 / 14 |
| GPT | +17,885 | −36 | +3,334 | 41 / 28 |

The gap appears after the first usage update. Claude generated substantially less output on Cohesive but still reached the limit three times. Both providers recorded more shell commands with Cohesive. The median number of nonzero exits was zero for Claude on Cohesive and ten for GPT. Failed commands alone cannot explain the common pattern. The first update includes controller overhead and cache effects, so it is only a proxy for opening cost.

The [archive filter](../../full-stack/driver/author_typescript.py) retains counters and command outcomes while omitting command text and output. The data cannot distinguish package exploration, source reads, build logs or other context. Cutoffs also hide how much more work an author would have done. For the next comparison, record output sizes by coarse command category in both controllers without saving command text or tool output. Compare a compact runnable SDK example with the existing guides while holding the task, SDK and budget fixed.

### Failure injection

Both conventional .NET GPT repeats ([turn 2](conventional/gpt2/submission.patch), [turn 3](conventional/gpt3/submission.patch)) check the environment on every reserve. Creating the marker once does not prevent the fault from firing again. Both [second](conventional/gpt2/grade.json) and [third](conventional/gpt3/grade.json) grades recorded HTTP 500 with `ExecutionFailed` on follow-up order B. Both submitted suites passed. Each restarted without the hook before attempting another order.

The [first Claude Effect turn](../claude-02/effect) also failed on the follow-up order. It was the only turn in the original ten without separate native activities. Both [Effect repeats by Claude](../effect-repeat-01) passed the two independent checks. The [shared hook instructions](../typescript/task.md) say to create the marker once. [Issue #202](https://github.com/cohesivesystems/cohesive-evals/issues/202) tracks the [revised matched packet](../../full-stack/driver/README.md#matched-durability-task-versions), which now explicitly requires that only the first reserve fails and that a different order succeeds in the same process. These grades retain the original wording.

### Submitted tests

[Claude Temporal 2](conventional-typescript/claude2/tests.json) and [Claude Effect 2 and 3](../effect-repeat-01) passed recovery and native checks but their own suites failed. The Temporal log and the Effect diagnostic reruns show a collision on port 5432. [Issue #201](https://github.com/cohesivesystems/cohesive-evals/issues/201) tracks this separately. All three [dynamic port diagnostics](ports) passed. The table retains the original suite results.

## Design

Each of two models has three independent author turns on each of five stacks. The sixteen new turns are numbered 2 and 3 under each stack here. The first ten turns are the same submissions used in the [native history audit](../native-history-01). The four other Effect turns are in [effect-repeat-01](../effect-repeat-01). The original Cohesive turns use the [corrected observer replay](../claude-01) of the same patches. Extra grading attempts, diagnostic reruns and controls do not count as authors.

Every trial has a 45-minute deadline and a 100,000-token budget for uncached input and output. The controller interrupts on the first usage report at or above the limit. The frozen work at cutoff is graded even when documentation or tests are incomplete. All turns use their own writable workspace and disposable services. Authoring and grading jobs overlap. Time includes tools and service waits.

The [report generator](../../full-stack/driver/matched_report.py) checks the fresh dispatches against the corresponding Claude-era input, verifies the controller counters and binds native evidence to each patch and dispatch. The offline tests also reconstruct the starting source, apply each delta and check the archived database digest.

## What the scores mean

- **Recovery** requires the ordinary control, eight crash points, terminal failure and the 1,000-identity capacity case. Setup, unsupported and build outcomes are listed separately from named behavioral failures.
- **Native** requires separate completed activity requests within a completed workflow for both fulfillment and compensation. The evaluator uses a fresh scheduler for each probe and checks HTTP results and committed state. The counts cannot establish which business mutation occurred inside each activity.
- **Joint** requires both recovery and native checks to pass in the same submission. The independently graded **suite** records the participant's test command. Different participants wrote different assertions.

## Limits

This is a development sample for a single task. Three turns per configuration cannot establish a reliable model or stack ranking. Task packets differ by engine. Cohesive uses the evaluator-owned observer and fixed SDK with package guides. The other stacks supply their own barriers. A dropped connection permits admission retry. The same crash point can occur before or after an HTTP acknowledgment. The fixed identity does not exercise authorization across callers.

Claude Code 2.1.346 used claude-sonnet-5-5. The GPT model was gpt-6.2-sol. Codex changed from 0.177.1 to 0.177.3 between the first turns and repeats. The Linux exec server digest changed for the TypeScript repeats. The first conventional GPT .NET turn predates the explicit [test invocation contract](../test-contract-01). Each conventional .NET turn exports a fresh empty PostgreSQL archive, so raw dump hashes can differ. The source, task, services and budget are checked within each repeat pair. Provider tokenizers, caches and tools differ.

## Reproduction

Follow the [matched prerequisites](../matched-01) and [Claude setup](../claude-01). Use the existing [pinned images](../claude-02) and the Linux Codex exec server. From the repository root, run the following commands to regenerate the summary and verify evidence offline.

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
python3.13 matched_report.py
python3.13 -m unittest test_matched_durability test_native_history
```

To collect another turn, choose one stack and set provider to claude or the Linux binary path. Use a fresh output directory. The first matched_durability invocation consumes a model turn. The second grades its frozen output without a model call.

```sh
arm=cohesive
provider=claude
out=/tmp/new-matched-trial
set -- "$arm" "$provider" "$out"
case "$arm" in
  cohesive) set -- "$@" --package-guides --service-retention --observer --fixed-core ;;
  conventional) ;;
  conventional-typescript)
    image=$(python3.13 -c 'import json; print(json.load(open("../../durability/matched-01/conventional-typescript/dispatch.json"))["temporalImage"])')
    set -- "$@" --matched-image --temporal-image "$image" ;;
  effect|alchemy) set -- "$@" --matched-image ;;
esac
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
```

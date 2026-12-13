# Repeated Effect durability trials

[Issue #199](https://github.com/cohesivesystems/cohesive-evals/issues/199) follows the [scheduler history audit](../native-history-01). The original Claude Effect submission completed workflows without scheduling separate activities. This preview asks whether independent authors using the same fixture make that choice again.

## Results

**All four fresh submissions passed all eleven recovery cases and both native checks.** The original Claude activity omission did not recur. Counting the first trial, Claude demonstrated separate activities on two of three submissions and GPT on three of three. These observations do not establish provider success rates.

| Model and turn | Recovery | Native activities, fulfillment / compensation | Submitted tests | Charged tokens | Stop |
| --- | ---: | ---: | ---: | ---: | --- |
| Claude 1 | [10/11](../claude-02/effect/grade.json) | [0 / 0](../native-history-01/claude/effect.json) | [14/14](../claude-02/effect/tests.json) | 86,966 | Completed |
| Claude 2 | [11/11](claude2/grade.json) | [4 / 4](claude2/native.json) | [11/12](claude2/tests.json) | 90,441 | Completed |
| Claude 3 | [11/11](claude3/grade.json) | [5 / 6](claude3/native.json) | [13/14](claude3/tests.json) | 78,939 | Completed |
| GPT 1 | [11/11](../matched-01/effect/grade.json) | [4 / 4](../native-history-01/gpt/effect.json) | [14/14](../matched-01/effect/tests.json) | 100,078 | Budget |
| GPT 2 | [11/11](gpt2/grade.json) | [4 / 4](gpt2/native.json) | [15/15](gpt2/tests.json) | 90,130 | Completed |
| GPT 3 | [11/11](gpt3/grade.json) | [4 / 4](gpt3/native.json) | [14/14](gpt3/tests.json) | 78,125 | Completed |

Each new history includes a reserve, a submit and either a reservation or release. [Claude 2](claude2/submission.patch) also records the result in an activity. [Claude 3](claude3/submission.patch) adds a decision and, for compensation, a status check. [GPT 2](gpt2/submission.patch) and [GPT 3](gpt3/submission.patch) both start with an eligibility check. The initial [terminal failure bug](../claude-02#effect) did not recur.

## Submitted suite failures

Both new Claude suites chose a starting port using 5300 plus the process ID modulo 500, incremented it for each server, and discarded child output. This range overlaps PostgreSQL on 5432. Their original readiness errors occurred at different steps. A [plain rerun](claude2-recheck.json) of Claude 2 moved the failure from after-release to before-result-commit.

The [Claude 2](claude2-ports.json) and [Claude 3](claude3-ports.json) diagnostic reruns captured EADDRINUSE on 5432. Both replayed the original patch and preloaded a Node listener via NODE_OPTIONS for the suite only. Each record includes the listener source, process IDs, ports, exceptions and test output. The original runs did not log bind errors, so the exact port on those first failures is unknown. The primary suite results remain unchanged. The independent evaluator runs the application on 5088.

## Method

Each model received two new isolated turns without previous solutions or grader feedback. Every turn started with the same public task, application files, empty work products, dependency image and PostgreSQL fixture as its original Effect run. The budget was 45 minutes or 100,000 uncached input plus output tokens, interrupted at the first reported crossing. Sessions overlapped. Each model's two new dispatch records match one another. During GPT 2 the controller rejected a compound shell command containing a file removal. The turn continued and its submitted suite ran independently during grading.

Claude Code stayed at 2.1.346 with claude-sonnet-5-5. The gpt-6.2-sol controller changed from codex-cli 0.177.1 to 0.177.3. The Linux exec server SHA-256 changed from 9d81b598… to f8fa7556…. The full hashes are in the dispatch records. This is a small development sample with different controllers and tokenizers.

The [matched grader](../../full-stack/driver/README.md#matched-durability-outputs) now produces independent recovery, submitted test and native execution results. It uses the same patch for all three. The native audit starts two fresh database and scheduler pairs. It verifies the HTTP result and ledger on each path before classifying scheduler history. Each workflow needs at least two distinct completed activity requests. Invocation counts do not measure performance or establish the exact contents of an activity.

## Controls

Regrading the frozen [Claude Effect](controls/effect.json) and [Claude Cohesive](controls/cohesive.json) submissions reproduced the previous native classifications. Both submitted suites passed. Effect failed one independent HTTP case and recorded no activities. Cohesive passed all eleven and recorded six activities per path. These are control replays of existing submissions, excluded from the fresh author count.

## Reproduction

Follow the [Claude](../claude-01) and [Codex](../matched-01) setup instructions. Use the original local Effect image. From full-stack/driver with the repository root on PYTHONPATH, choose one provider and a fresh output directory. The first driver invocation consumes a model turn. Grading uses the frozen session and makes no model call.

```sh
out=/tmp/new-effect-trial
set -- effect claude "$out"
# For Codex use the following line instead.
# set -- effect "$binary" "$out" --matched-image
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
python3.13 -m unittest test_native_history test_matched_durability
```

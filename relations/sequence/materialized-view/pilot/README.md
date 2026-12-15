# Independent Load Search pilot

## Results

**20 of 24 submissions passed every applicable check.** Both models passed five of six stages on each stack. The failures differed by task. Neither model produced the requested Cohesive view from a stub. Once given a working view, both passed every extension. Both conventional implementations refreshed a missing Load during Facility fan-out.

| Stage | GPT conventional | GPT Cohesive | Claude conventional | Claude Cohesive |
| --- | --- | --- | --- | --- |
| 1. Paged backfill | Pass | Stub at limit | Pass | Different storage |
| 2. Facility names | Pass | Pass at limit | Pass | Pass |
| 3. Incremental updates | Pass | Pass at limit | Pass | Pass |
| 4. Facility fan-out | MV-09, MV-11 | Pass unchanged at limit | MV-09, MV-11 | Pass unchanged |
| 5. Recovery | Pass | Pass unchanged at limit | Pass | Pass unchanged |
| 6. Add Carrier | Pass | Pass at limit | Pass | Pass |

Every cell starts independently. Stage 6 uses the qualified stage 5 code even if the model's earlier attempt failed. A pass at the limit describes what the frozen file did under test. It does not establish that the author completed verification.

### What failed

* **Getting started with Cohesive.** GPT's stage 1 submission retained the throwing stub. [Claude's submission](results/1-claude-Cohesive.cs) bypassed the required adapter, creating its own search_views and search_documents tables. The grader could not attach its observer. These are two incomplete attempts with runtime exits and no named behavioral verdicts. The second also violated the stack requirement. We did not grade the custom layout for document correctness.
* **Conventional fan-out.** [GPT](results/4-gpt-Conventional.cs) and [Claude](results/4-claude-Conventional.cs) selected distinct Load IDs from Stops, including an orphan. Both failed the shared rename and ownership checks. In separate diagnostic copies, joining Stops to existing Loads on the owner ID made all 11 checks pass for each. The published scores retain the original submissions. The failure concerns unnecessary work. It does not show that the persisted documents were wrong.
* **Observer coverage.** Two GPT conventional results started as unsupported. The unchanged stage 1 and 5 submissions passed after the [probe corrections](#evidence-collection). The other 22 grades were identical. The initial distribution was 18 passes, two behavioral failures, two runtime exits and two unsupported runs.

### Author effort

Totals include all six attempts in each row, including incomplete submissions. Charged tokens equal uncached input plus output. Cache reads are excluded. These counts describe usage, not dollar costs.

| Model and stack | Uncached input | Output | Charged | Shell commands | Author seconds | Added / removed lines |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GPT conventional | 111,351 | 97,294 | 208,645 | 87 | 2,041 | 1,232 / 401 |
| GPT Cohesive | 348,990 | 35,066 | 384,056 | 199 | 863 | 45 / 4 |
| Claude conventional | 55,476 | 27,819 | 83,295 | 24 | 235 | 246 / 40 |
| Claude Cohesive | 118,495 | 23,351 | 141,846 | 72 | 246 | 157 / 4 |

Both models needed fewer edits to extend the working Cohesive view. Across stages 2–6, GPT added 45 lines and removed four on Cohesive, while Claude added 18 and removed none. Those totals include zero edits for fan-out and recovery. Conventional edits also include unrelated rewrites. The counts measure physical edits relative to each checkpoint, not the minimum code required or the size of a single cumulative application.

GPT reached the 60,000-token threshold on every Cohesive attempt. All other turns finished normally. The controller stops on the first usage report at or above the threshold, so charges can overshoot. Treat GPT's shorter Cohesive times as budget-limited. Across six stages its opening requests used 14,055 uncached tokens on Cohesive and 12,805 on conventional. Later requests accounted for 236,389 of the 237,639 additional uncached tokens on Cohesive. Recorded shell output was about 1.29 MB versus 0.17 MB. Six and five outputs respectively lacked byte counts. The association suggests testing a smaller API discovery surface. It does not establish causality.

**[Discovery follow-up](discovery/README.md).** All eight independent repeats of stages 1 and 2 passed with a packaged SDK example visible in the Cohesive workspaces. The two initial setup attempts improved from runtime exits to passes. GPT still reached its token limit on the Cohesive extension. The 24 original results above remain unchanged.

**[Package-only follow-up](package-only/README.md).** All eight repeats passed within budget when the example was available only through the adapter package. GPT's shell returned the guide in both turns. Claude's logs do not establish whether it read the file.

## Design

One fresh session per stage, provider and implementation gives 24 attempts. Both providers receive the same [cumulative task](tasks.md) and the same [stack-specific observer contract](stack.md) within each implementation. Stage 1 starts from a stub. Later stages start from the previous passing reference, stripped of inactive branches. The contract already reflects the requested stage. The author submits only Search.cs. No edit is required if the previous implementation already meets the new requirement. In particular, Cohesive delegates fan-out and recovery to its adapter. Report unchanged submissions separately.

Each session gets 45 minutes or 60,000 uncached input plus output tokens at the first observed crossing. Cache writes count as new input. Use GPT via Codex and Claude via Claude Code. Each controller has its own built-in overhead and tool interface. Both can build offline, with no service access. Report cumulative correctness, stop reason, tokens, completed shell commands, elapsed time and lines changed relative to the supplied checkpoint. Keep infrastructure, unsupported instrumentation, build and runtime failures separate from named behavioral failures. A single observation per cell cannot establish model rankings or a completion probability.

## Reproduce

Use Python 3.13 and Docker. Restore the qualified package versions into the local NuGet cache. The author and grader reuse the [pinned controller sources](https://github.com/cohesivesystems/cohesive-evals/tree/dffeb9c76a8ea5c13e38cba1479716d25069fad9/cross-layer/order-fulfillment/full-stack/driver) from the fulfillment branch. From the repository root, with that commit available locally, prepare a temporary driver directory and enter the pilot directory.

```sh
out=$(mktemp -d)
git archive dffeb9c76a8ea5c13e38cba1479716d25069fad9 cross-layer/order-fulfillment/full-stack/driver | tar -x -C "$out" --strip-components=3
export PYTHONPATH="$out/driver"
cd relations/sequence/materialized-view/pilot
python3.13 grade.py "$out/calibration" Conventional 1
```

For live turns, use authenticated Codex and Claude Code clients, the Linux Codex exec server for the Docker architecture, and the controller's offline uv cache for mcp 1.30.0. Live turns send the prompt and author-visible content requested by the model to its provider. Keep dispatches, raw controller logs and workspaces outside Git. Use a new directory for every attempt.

```sh
python3.13 author.py "$out/turn" gpt Conventional 1 --binary "$EXEC_SERVER"
python3.13 grade.py "$out/grade" Conventional 1 --source "$out/turn/submission.cs"
```

Use claude in place of gpt without the binary argument. Repeat for Cohesive and stages 1 through 6. The grader rebuilds from evaluator-owned files and the frozen submission in a separate disconnected container with fresh PostgreSQL and MongoDB. The author cannot access that container or the private scorer. As in qualification, the scorer and submitted code share a .NET process during grading. This design assumes cooperative submissions.

## Evidence collection

The December pilot used Codex CLI 0.177.3 with `gpt-6.2-sol` and Claude Code 2.1.346 with `claude-sonnet-5-5`. The four model and stack combinations ran concurrently, each in ascending stage order. Every turn had a new context. Author seconds exclude evaluator setup and grading. The two clients expose different tools, so compare shell commands within a provider. A Codex file-change event may edit multiple lines. Claude edits via its shell. Times include generation and tool latency under changing concurrent load.

For the original observer use [8aa0804](https://github.com/cohesivesystems/cohesive-evals/commit/8aa0804eeedf4ccaabac3788193b391f4bb43266). Its PostgreSQL probe handled quoted schema names but missed unquoted `public.loads`. It also expected the last binding in a reverse query to be the limit, even when the author correctly used `LIMIT $3` followed by additional parameters for scope and a second key. The first correction recognized both schema spellings after FROM, JOIN and INTO. The second accepts extra bindings only for a string key and cursor followed by an integer and a trailing `LIMIT $3` in the statement. The scorer still checks the observed page size against the bound. Replay the exact same frozen files with the updated probe. The original and final grades use the same container images. The original qualification matrix retained every reference and fault verdict.

For each attempt use a folder named `{stage}-{provider}-{arm}`, for example `2-gpt-Cohesive`. Store the original grading directory as `grade` and the revised one as `final` within it. From the pilot directory run the following command with a fresh destination.

```sh
python3.13 collect.py "$out" "$out/results"
```

[results.json](results/results.json) includes original classifications, replay verdicts, runtime identities, usage and source hashes. Each changed submission has a corresponding C# file. For an unchanged submission, reconstruct Search.cs using the stub or previous reference via [author.py](author.py). The collector verifies that the providers had identical starts, task texts and package manifests for each arm and stage. Its inputs and prompt fields are SHA-256 digests of sorted-key Python JSON encodings. The opening uncached input is the first reported input less cache reads. Shell bytes count only logged UTF-8 output after controller truncation. Missing outputs have their own count. These are descriptive measures and do not attribute model tokens to individual tools. The tests check source hashes, token totals and coverage of cumulative checks. Provider transcripts and tool outputs stay private.

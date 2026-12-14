# GPT TypeScript rehearsal

Three fresh Codex turns started from the qualified [TypeScript fixtures](https://github.com/cohesivesystems/cohesive-evals/tree/598b513/cross-layer/order-fulfillment/conditions). Each received the same request, a separate restore of the same held order and only its own application. All three submitted a migration, tests and deployment instructions. No maintainer changes were needed to grade the submissions.

| Submission | Private HTTP checks | Submitted tests | Seconds | Gross tokens | Charged tokens | Output tokens |
|---|---:|---:|---:|---:|---:|---:|
| [Conventional](conventional-typescript/submission.patch) | 33/33 | 4/4 | 108.0 | 223,665 | 44,849 | 4,745 |
| [Effect](effect/submission.patch) | 33/33 | 4/4 | 98.1 | 209,556 | 19,604 | 4,364 |
| [Alchemy](alchemy/submission.patch) | 33/33 | 6/6 | 115.0 | 212,216 | 21,752 | 5,013 |

All authors added an integer allowance with a default of zero, bounded it by the remaining quantity and tested the migration on PostgreSQL. Conventional added a domain function. Effect extended the typed transition. Alchemy added a command, an event and a Story. Effect and Alchemy also added a database constraint requiring a zero allowance when the order is unheld.

The controller requested `gpt-6.2-sol` through Codex CLI 0.177.1. The sessions overlapped. Each had 45 minutes or 60,000 uncached input plus output tokens under the [calibration policy](../../../full-stack/driver/CALIBRATION.md). The conventional turn reused 178,816 input tokens, Effect 189,952 and Alchemy 190,464. Cache reuse and input volume both affected the charge. These are single development observations with overlapping execution, insufficient for ranking the frameworks.

## Scope and audit

Each non-root author worked inside a disconnected container without MCP tools. The input tree had no Git history and the image lacked ripgrep. All three recovered from failed discovery commands. Dependencies were mounted through the image at `/node_modules`. The task specified the migration command and the existing build entry point.

The driver reconstructed each patch and checked source bytes before grading. It ran the independent [33 checks](../../../full-stack/driver/grade_release.py) with migration replay and a host restart. It ran each submission's own `npm test` separately on another fresh restore. Counts for submitted tests reflect different suites. The broader baseline checks applied to the starting fixtures only.

Each folder contains the dispatch and source hashes, termination and usage record, compressed usage and tool outcome events, final synthetic database with checkpoint digest, source patch and both grades. The event projection omits message text, commands and command output. The final database captures author activity. A continuation needs an explicitly verified partially shipped checkpoint.

## Reproduce

From the repository root, audit the recorded usage and database hashes without a model call.

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
python3.13 -m unittest test_preview_release test_release_oracle test_session_services test_budget
```

For a new paid or quota-consuming turn, use authenticated Codex, Docker, the pinned PostgreSQL image and a matching Linux exec server. Set `binary` to the absolute executable path. This run used the [0.177.1 release](https://github.com/openai/codex/releases/tag/rust-v0.177.1) for Linux ARM64. Choose a new output path for each condition.

```sh
arm=conventional-typescript
out=/tmp/next-gpt-$arm
python3.13 author_typescript.py "$arm" "$binary" "$out"
python3.13 author_typescript.py "$arm" "$binary" "$out" --grade-to "$out/evidence"
```

The second command grades the saved session without dispatching another model. Keep the local author image until grading finishes.

## Continuation results

[Issue #176](https://github.com/cohesivesystems/cohesive-evals/issues/176) added nine fresh sessions. Each cell links to the submitted patch and reports **charged tokens / passing tests in the submitted suite**, including inherited tests. All nine completed within budget and passed the independent task grader without maintainer repairs.

| Task | Conventional | Effect | Alchemy |
|---|---:|---:|---:|
| Cancel remainder | [21,228 / 5](remainder/conventional-typescript/submission.patch) | [38,831 / 5](remainder/effect/submission.patch) | [56,439 / 8](remainder/alchemy/submission.patch) |
| Ranked picking | [36,362 / 6](ranked/conventional-typescript/submission.patch) | [24,709 / 5](ranked/effect/submission.patch) | [31,652 / 8](ranked/alchemy/submission.patch) |
| Shippable view | [41,683 / 4](dispatch-view/conventional-typescript/submission.patch) | [18,554 / 5](dispatch-view/effect/submission.patch) | [36,759 / 6](dispatch-view/alchemy/submission.patch) |

* **Cancellation** started from each release submission and its database. The driver added a three-unit reservation and seven available units, released two, shipped one through HTTP and verified the ledger after restart. Each arm passed 310 observations across both serial orderings and three races, including retries and restarts.
* **Ranking** inherited cancellation source and data. The driver installed warehouse tables, cancelled the remainder and checked stock rose to nine across restart. The grader inserted the 120-order cohort directly because the Node seed command assumes an empty database. Each arm passed 15 checks including repeated SKUs, location changes, restart and the inherited ledger.
* **Shippable view** branched from the release source and the saved cancellation **input** database. The driver enabled logical replication, added a control order and adapted the task's launch command to Node. Each submission handled 24 committed writer changes and two resyncs while preserving the unrelated tuple.

Each input directory records the preceding database and patch digests. The grader restored that input separately for each schedule and for npm tests. These are task-specific checks. There was no cumulative rerun of every prior suite or [durable execution qualification](../../../durability/typescript).

To repeat an individual continuation from the archived parent using the driver directory and environment above, choose remainder, ranked or dispatch-view. Only the first command dispatches a model.

```sh
task=remainder
out=/tmp/next-gpt-$task-$arm
python3.13 continue_typescript.py "$task" "$arm" "$binary" "$out"
python3.13 continue_typescript.py "$task" "$arm" "$binary" "$out" --grade-to "$out/evidence"
```

# GPT partial-release rehearsal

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

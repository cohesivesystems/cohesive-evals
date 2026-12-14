# Native durable execution comparison

[Issue #180](https://github.com/cohesivesystems/cohesive-evals/issues/180) compares fulfillment recovery under the [public protocol](../../protocol.md). The TypeScript starting point is the original application with the two package files in each condition directory substituted before authoring. The [PostgreSQL-only submissions](../gpt-01) were withheld. Each new session had the same original database, locked offline dependencies, no maintainer feedback and a 45-minute or 60,000 uncached-input-plus-output token budget. The [driver](../../../full-stack/driver/native_typescript.py) derives each packet from the [same requirements](../task.md), prescribing a different engine and placing post-commit barriers before activity acknowledgement.

## Results

| Condition | Scheduler | Recovery cases | Persistent capacity | Evidence |
|---|---|---:|---|---|
| Conventional .NET | Durable Task | 10/10 | Passed | [Existing pilot](../../pilot/conventional/evidence) |
| Cohesive .NET | Durable Task interpreter | 10/10 | Passed | [Guided implementation](../../pilot/cohesive/evidence) |
| Conventional TypeScript | Temporal | 10/10 | Passed | [Frozen run](conventional-typescript/run) |
| Effect | Effect Workflow over Cluster | 10/10 | Passed | [Frozen run](effect/run) |
| Alchemy | Domain sagaEngine over Cluster | 10/10 | Passed | [Frozen run](alchemy/run) |

All three new sessions reached the token cutoff. The controller stops on the first usage report at or above 60,000, so the final report can exceed the threshold. These are grades of the files present at interruption, with no maintainer repairs. Passing the independent checks does not imply a complete author submission. In the [PostgreSQL-only pilot](../README.md), all three authors completed their turns under the same budget.

| TypeScript arm | Charged tokens | Overrun | Seconds | New tests | Submission notes |
|---|---:|---:|---:|---|---|
| Temporal | 65,909 | 5,909 | 368.1 | Yes | Yes |
| Effect | 63,601 | 3,601 | 139.3 | No | No |
| Alchemy | 60,836 | 836 | 259.9 | Yes | No |

**Original discrepancy** ([#182](https://github.com/cohesivesystems/cohesive-evals/issues/182)). Temporal's [npm suite](conventional-typescript/run/tests.json) passed 14/14. Effect's [three inherited tests](effect/run/tests.json) passed with no additional recovery tests. Alchemy's [initial npm run](alchemy/run/tests.json) hit the harness's 120-second suite timeout. The [same frozen patch on a fresh restore](alchemy/run/tests-retry.json) with a 300-second suite limit failed. The retained log tail includes missing crash markers, 10 units available where 7 were expected, and HTTP 200 instead of 500 in the terminal failure case. The submitted suite reuses one test database across crashes and waits 15 seconds for markers. The independent verifier isolates cases and allows 30 seconds for a marker. See the follow-up below for the controlled reruns. The per-request recovery window remains 120 seconds.

The no-crash controls showed three Temporal executions of `fulfillOrder`. The two Cluster databases each showed three `OrderFulfillment` runs and ten activity messages. Each [Temporal](conventional-typescript/lock-probe.json), [Effect](effect/lock-probe.json) and [Alchemy](alchemy/lock-probe.json) external probe retained both result URLs and completed the interrupted reservation exactly once in the final ledger.

The Temporal patch added 426 lines and removed 94 under `src/`. Effect added 335 and removed 110. Alchemy added 345 and removed 100. These are `git apply --numstat` counts including hooks and migrations, excluding dependency locks, documentation and tests. The smaller Effect submission was missing deliverables. Patch volume gives a rough view of restructuring only.

## Interpretation

The [.NET pilot](../../pilot) supplies existing evidence. Conventional .NET used one GPT-6.2-astra session with a 60-minute limit. Cohesive is a maintainer-guided replacement using a published SDK. The new TypeScript runs use GPT-6.2-sol with overlapping sessions. Compare observed recovery and implementation choices. The different provenance, budgets, SDKs and one sample per condition preclude a model or productivity ranking.

The conventional .NET submission puts business decisions into a Durable Task orchestrator and five activities. Application code owns the queue, HTTP identities and results. Cohesive keeps the fulfillment process and binds HTTP admission and result queries to the native interpreter. Both retain transactional business receipts. Both existing .NET submissions also passed 52 G0 checks and three 60-command invariant sequences. The native TypeScript pilot targets recovery and capacity only.

The TypeScript verifier reuses the [ten crash and control cases](../../verify.py) and [capacity assertions](../../pilot/capacity.py), adding concurrent duplicate requests. Each case starts with fresh stores. A scheduler survives the API and worker kill. For acknowledged requests the verifier waits on the original result URL before replaying. It checks the ledger independently of the host. A new host must also serve retained results after a second restart. The 120-second recovery window starts after readiness. A separate npm test grade uses another restore. Scheduler samples are diagnostics, independent of the HTTP assertions. Temporal visibility is eventually consistent. Effect and Alchemy share the underlying Effect Cluster implementation.

### Where recovery lives

All three TypeScript submissions retain request identity, capacity and public outcomes in PostgreSQL. Their dispatchers reconcile pending admissions with durable engine executions. Transactional receipts protect stock and order effects if the engine retries an activity after the database commit. The existing order lifecycle module stays unchanged in all three. The shared starting fulfillment function had to be split into workflow and activity code.

* [Temporal](conventional-typescript/run/submission.patch) starts a worker in the API process and uses the operation ID to reject duplicate workflow starts. It separates inspection, debit, submission, reservation and refund. A final publication activity writes the public result. A dispatcher also checks closed workflows. The publication hook interrupts that activity **before workflow closure**, so this case exercises a different ordering than the protocol's post-completion publication window.
* [Effect](effect/run/submission.patch) executes a typed Workflow via SingleRunner and ClusterWorkflowEngine with SQL storage. The dispatcher polls the workflow exit before publishing it. The application derives per-step receipt keys.
* [Alchemy](alchemy/run/submission.patch) wraps the same ClusterWorkflowEngine with Alchemy Domain's sagaEngine. Each activity obtains its receipt identity from CurrentActivity. The application still implements admission, the workflow and result publication. This exercises the native adapter locally, without deploying Alchemy infrastructure.

The stock reservation lock probe uses no author-provided hooks. It interrupts the real reservation insert after the debit and order submission have committed. A successful replay must recover the original URL, commit one reservation without another debit and retain the completed control URL.

## Reproduce

From the order-fulfillment directory on Linux ARM64 Docker (including Docker Desktop), build a local Temporal CLI image using the pinned release. The scheduler runs inside the disconnected network namespace of the evaluated container.

```sh
set -e
dir=$(mktemp -d)
curl -fsSL https://github.com/temporalio/cli/releases/download/v1.10.2/temporal_cli_1.10.2_linux_arm64.tar.gz -o "$dir/cli.tar.gz"
echo "f56b84b9df7c2cccd066e6e6bced63692b15783b7876b456410cc3d7974fbcc3  $dir/cli.tar.gz" | shasum -a 256 -c -
tar xzf "$dir/cli.tar.gz" -C "$dir" temporal
image=$(docker build -q -f durability/typescript/native/Temporal.Dockerfile "$dir")
```

For a fresh quota-consuming session, use the [Linux exec server and Codex version](../../../campaigns/multi-model-preview-01/gpt-typescript-01) from the original rehearsal. Set `binary` to the executable path. For effect and alchemy omit both occurrences of `--temporal-image "$image"`. The second command grades a frozen session without another model call.

```sh
export PYTHONPATH="$(cd ../.. && pwd)"
cd full-stack/driver
arm=conventional-typescript
out=/tmp/native-$arm
python3.13 native_typescript.py "$arm" "$binary" "$out" --temporal-image "$image"
python3.13 native_typescript.py "$arm" "$binary" "$out" --temporal-image "$image" --grade-to "$out/evidence"
```

### Independent replay

Run the archive audit from the driver directory without credentials or model calls.

```sh
python3.13 -m unittest test_native_typescript
```

For a hook-free replay on the reconstructed submissions, from the order-fulfillment directory run the following command with the local image built above. This reproduces the original reservation lock probe. Docker builds the pinned packages, then runs the candidate offline. Optional `--arm effect` or `--arm alchemy` skips Temporal and only requires PostgreSQL.

```sh
PYTHONPATH=../.. python3.13 durability/typescript/probe.py /tmp/native-control --native durability/typescript/native --temporal-image "$image"
```

## Follow-up on the Alchemy suite

The [successive-crash investigation](../successive) reproduced the original failure. With longer test waits and the pool closed before database removal, the same application passed the submitted scenarios. The original grade above is preserved.

The [matched follow-up](../../matched-01) includes independent authoring turns for all five conditions, including a new Cohesive submission.

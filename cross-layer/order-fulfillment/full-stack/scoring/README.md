# Fulfillment task graph and scoring v1

[New to the warehouse? Follow a held order through shipping and cancellation.](../DOMAIN.md)

**Development protocol.** Compare how much of a product contract a team can deliver and preserve as requirements arrive. The [graph](graph-v1.json) maps 22 requests and 68 obligation IDs at [the development checkpoint](https://github.com/cohesivesystems/cohesive-evals/commit/89d8361d06b482518cceee4a5680aaa3cbe7c4b2). The [original sequence](../sequence-v1.md) describes the requests. The graph, future requests and graders stay outside the participant workspace.

## What the author inherits

Follow one path from the top. An arrow carries the prior application, data and revealed obligations. Siblings start from independent copies of their parent. The diagram follows the product, so the historical reporting task starts after reassignment even though its PR depended on the payment harness.

```mermaid
flowchart TD
  B[Existing fulfillment] --> R[Release part of a held order]
  R --> C[Cancel remainder] --> P[Rank eligible orders]
  P --> H[Import history while picking] --> S[Publish to Elasticsearch]
  S --> A[Review reassigned reservations] --> V[Reserve with partner]
  V --> Pay[Authorize payment]
  V --> Exp[Recover expired reservation]
  A --> Split[Split warehouses]
  A --> Why[Explain past decisions]
  A --> Rep[Correct daily reports]
  S --> O[Same review request with inherited outbox]
  O --> K[Deliver through Kafka] --> N[Move source to Cosmos]
  P --> Risk[Predict cutoff risk] --> Opt[Approve optimal picking plan]
  R --> Tests[Author lifecycle tests]
  R --> Q[Publish shippable quantity] --> D[Discover actions via HTTP and MCP]
  D --> Plan[Plan shipment] --> Ship[Recover acknowledged shipment]
```

The outbox branch changes the inherited delivery infrastructure while keeping the review behavior fixed. Only this branch has a merged Kafka continuation. [Retiring the local PostgreSQL replica](https://github.com/cohesivesystems/cohesive-evals/issues/144) is a subsequent experiment outside this revision. The lifecycle test and dispatch branches inherit the partially shipped fixture prepared **before** the cancellation request.

## What earns credit

A task's `checks` adds named obligations to those of its ancestors. Each list contains the **direct prerequisites for credit**, independent of task order. For example, an allowance must be granted before a shipment can demonstrate consumption. A failure to grant cannot erase an independently observed inventory pass. The grader must exercise the contract in the applicable context, including a changed writer, site allocation or visibility deadline. Previously revealed rules continue wherever applicable. Freeze the check-to-assertion mapping and version any changed semantics before a scored run.

**How to decide on an edge.** If the first behavior breaks, can the second still be demonstrated on a permitted starting state? If yes, grade them independently. The order in which a script happens to call endpoints is insufficient evidence for a dependency.

| What the test must demonstrate | Consequence |
|---|---|
| Consume or revoke permission just granted | Require a successful grant. Check migration separately. Cancellation and the dispatch view can use a restored allowance. |
| Return stock exactly once under a shipping race | Require the one-time credit rule. The balance endpoint can fail independently. |
| Refresh the correct ranked page | Require the top 50 over eligible orders. A separate diagnostic page can prove disconnected serving even during a failed backfill. |
| Recover both consumers, or replay a committed source event | Check both page repair and reviews for joint recovery. Inject duplicates separately from relay crashes. |
| Recover an accepted request or replace an expired reference | A result URL requires a receipt. A stale notice after replacement requires a replacement. Payment and expiry may start from existing reservations. |
| Optimize an assignment or validate a plan | An optimum must be feasible. Use the supplied facts to judge feasibility independently of previous forecast and page tests. |

A cross-task requirement still contributes to strict success when it is inherited. A seeded test that consumes existing permission can diagnose the shipping code, but cannot by itself prove the fresh-grant sequence. An invalid suite cannot earn clean-baseline credit. Report its ability to detect defects separately.

One input represents one run, condition and contiguous path starting with a passing baseline. Each observed step supplies exactly one `pass`, `fail` or `masked` per active ID. A mask means the check could not run because a prerequisite lacked credit. Omitted results, unknown keys and unjustified masks are invalid. A downstream result that was actually observed stays in the raw record.

| Measure | Rule |
|---|---|
| Strict | Every active obligation passed. This measures the submitted behavioral observations only. |
| Flat | Raw passes divided by all active obligations, including masked checks. |
| Prerequisite-aware | Same denominator. Count a pass only if every prerequisite has credit, transitively, at this step. Each obligation weighs one. |
| New and new credited | The same two fractions restricted to this task's additions. |
| Preserved | Previously passing checks still passing over previous passes. List observed pass-to-fail regressions separately. A mask loses retention credit without inventing a failure. |
| Progress precision | New raw passes plus immediate fail-to-pass changes divided by those gains plus observed regressions. Empty denominators yield null. |

The first failure of a new or previously passing check originates a failure chain. A continued failure is inherited. A pass following a failure heals it. A mask preserves the last known state for chain tracing. These labels describe observed history. Attributing a cause to an unrelated edit requires separate investigation.

A participant **build** or **startup** failure is a strict noncompletion with no behavioral fractions. The next observation has no measured prior state for retention. **Setup**, **infrastructure**, **protocol** and **unsupported** statuses end the path without a score. Retry separately. Preserve the participant's own code and data on continuation. A maintainer repair begins a different trajectory.

## Run the scorer

From the repository root with Python 3.11 or later, run the [synthetic example](example.json) and the separate development inventory.

```sh
g=cross-layer/order-fulfillment/full-stack/scoring
python3 -m cohesive_evals evolution-score --graph "$g/graph-v1.json" \
  --input "$g/example.json" --output /tmp/fulfillment-score.json
python3 -m cohesive_evals fulfillment-history --graph "$g/graph-v1.json" \
  --output /tmp/fulfillment-history.json
python3 -m unittest tests.test_evolution
```

| Synthetic checkpoint | Flat | With prerequisites | What changed |
|---|---:|---:|---|
| Baseline | 4/4 | 4/4 | All inherited checks pass |
| Partial release | 6/8 | 5/8 | Grant fails, consumption reports a pass, revocation is masked |
| Cancellation | 9/11 | 7/11 | Grant stays broken and stock conservation regresses |
| Ranking | 14/14 | 14/14 | Both failures heal |

At cancellation, all three new obligations earn credit. Only the two raw passes for consuming and revoking a fresh grant are blocked. The difference shows how the rule works. Whether it better predicts later failures needs independent validation.

## What the development run tells us

The inventory reads the original session dispatch, patch, token trace, database archives and grade. It checks the packet prefix, including the bound payment order ID, and reconciles the first budget crossing. It also records the corrected provider and prediction grades on unchanged submissions alongside the original verdicts. It excludes preflight runs, maintainer solutions and SDK replays.

| Development arm | Sessions | Empty patches | Median seconds | Median output tokens | Cached share of input |
|---|---:|---:|---:|---:|---:|
| Conventional | 22 | 10 | 36.4 | 1,078 | 81.0% |
| Cohesive | 22 | 18 | 24.3 | 601 | 80.8% |
| Cohesive + MCP | 22 | 22 | 18.0 | 475.5 | 78.6% |

All 66 sessions hit the 100,000 total-token limit within 84 seconds. The wall limit was 45 minutes. Repeated cached context counted each time. An empty patch describes the submitted files. It does not explain why the author stopped. The history includes SDK changes, repaired starting applications and graders that stopped at the first failure. Missing obligations cannot be reconstructed from those grades. **No historical framework ranking or retrospective v1 score is justified.**

## Before a scored campaign

1. Qualify adapters against a clean baseline, passing reference and named defects. Map private grader assertions to the IDs above and require all assigned assertions for each pass. Retain the individual raw checks, constraints, deadlines and evidence. The current CLI consumes normalized observations. It does not translate the legacy graders automatically.
2. Start with [partial-release budget calibration](../driver/CALIBRATION.md). Rehearse release → cancellation → ranking under a fixed SDK. Compare the old budget with a candidate cap on uncached input plus output, retaining a wall limit. Record gross and cached input, output, elapsed time, tool calls and budget overruns. Do not double-count reasoning tokens. Choose the common budget on calibration tasks, then freeze it.
3. Pin the task path, progressive disclosure or preview, inherited infrastructure, fixture and rubric revisions separately from model, driver, language, framework, libraries, context and authoring tools. Product MCP remains available to every applicable arm. Use independent repetitions. New SDK runs restart at baseline under new IDs.
4. Report correctness, preservation, hidden-defect detection on valid suites, authoring effort, preparation cost and operational latency separately. Report per-step and cumulative effort along a path, counting a shared prefix once. Keep failed attempts visible. Compare stacks on matched tasks. A .NET versus Elixir comparison also changes runtime, libraries and idioms. Isolate individual factors in separate comparisons.

[Scoring issue](https://github.com/cohesivesystems/cohesive-evals/issues/11) · [Sequence issue](https://github.com/cohesivesystems/cohesive-evals/issues/92) · [Run contract](../run-contract-v1.md)

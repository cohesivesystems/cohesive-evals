# TypeScript shipping preview

The [campaign](campaign.json) lists the standalone applications in [conditions](../../conditions). Each ships with a locked dependency tree, a Fastify host, a PostgreSQL repository and visible shipping tests. The conventional implementation uses plain functions. Effect models conflicts as typed failures. Alchemy calls the pure decision and evolution handlers registered with its aggregate. The Alchemy Story test executes the model in memory, checking the recorded events, rejection and final state.

The comparison varies the order lifecycle implementation. Each standalone fixture carries the same request parsing, catalog, fulfillment worker, seed logic and PostgreSQL layout. Both framework applications use the same HTTP adapter. The service stores snapshots under a PostgreSQL row lock so that it can inherit the original database. Alchemy's Effect Cluster host, native event persistence and proofs are outside this run. The Effect application uses typed errors and schema decoding at the decision boundary. Neither application rewrites the stock and fulfillment worker in its framework.

From the repository root, choose a fresh output directory. Docker needs registry access for the dependency image build and the [pinned PostgreSQL image](../../full-stack/driver/author_database.py) available locally.

```sh
cd cross-layer/order-fulfillment/full-stack/driver
python3.13 -m unittest test_release_oracle test_preview_release
python3.13 preview_release.py /tmp/shipping-preview-01
```

Each application compiles offline and runs its visible tests. The grader checks the inherited held order, rejection and persistence across restart. After that passes, it applies the private [reference patch](../../full-stack/partial-release/references) to a temporary copy and runs the 33 partial-release assertions against a fresh restore. Output includes source and reference hashes. Keep references, campaign files, graders and evidence outside participant workspaces.

The [replay results](evidence) cover shipping on all three stacks. The [conventional](evidence/conventional-baseline.json), [Effect](evidence/effect-baseline.json) and [Alchemy](evidence/alchemy-baseline.json) baselines each passed 52 HTTP checks, 180 inventory and request-identity commands, 20 packing route checks and 130 lifecycle paths with 450 persisted steps. Each run exercised the following existing evolution profiles, including checks after a clean restart.

| Profile | Recorded steps | Visible examples |
|---|---:|---:|
| Per-order quantity limits | 118 | 5 |
| Cancellation | 92 | 5 |
| Packing, including two concurrent command pairs | 29 | 2 |

These checks overlap with the original route and lifecycle coverage. Treat each count as a description of the workload. See [verification instructions](../../verification/README.md) for the separate baseline run.

The recorded baseline summaries match across the three conditions. The two concurrent command pairs can have different legal winners. The summaries report their counts. These are maintainer reference runs under [#167](https://github.com/cohesivesystems/cohesive-evals/issues/167). No authoring sessions were scored.

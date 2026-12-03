# Independent indexing and fulfillment review

[Issue #90](https://github.com/cohesivesystems/cohesive-evals/issues/90) · [Frozen task and oracle](protocol.md) · [Results](results.json)

A direct SQL writer moves reservation lines. The index must repair two location pages. Fulfillment review must record each move, even when the same line travels between the same orders twice. Each consumer can stop and recover independently.

## Reference design

Both arms use PostgreSQL logical replication as their source of committed changes. This is a CDC implementation. There is no application outbox table or broker. One publication carries reservation rows to two subscribers. The index subscriber also subscribes to the orders and stock needed for its inherited page query. PostgreSQL supplies the initial copies, durable slots, transaction ordering and subscriber progress. The workflow subscriber keeps a copy of reservation rows, so its trigger sees the previous and new order IDs.

| Responsibility | Conventional | Cohesive |
|---|---|---|
| External SQL writer, capture and independent delivery | Same PostgreSQL publications and subscriptions | Same |
| Index | Inherited EF page query and conventional dirty-key worker | Inherited relation, relation-derived parent lookup and SDK worker |
| Workflow effect | A subscriber-side SQL trigger inserts one fulfillment review item in the same database transaction as the replicated update | Same |
| Operational changes | Qualify table names in capture functions for the apply worker's restricted search path. Enable inherited capture triggers for replicated writes. | Enable the SDK's generated capture triggers for replicated writes. |

The [publications](publications.sql), [subscriber registration](subscribe.sql), [index setup](index-replica.sql) and [workflow](reviews.sql) are application/deployment code. The grader uses direct writes, public HTTP reads, Elasticsearch document versions, the review ledger and progress barriers. The small marker table belongs to the grader and establishes that each active subscriber has passed a transaction before assertions run. Source writes can continue during bootstrapping: after the initial copy, pause index apply while building its first generation and enabling replica triggers, then resume.

## What passed

- Both indexing hosts restarted after replica-trigger enrollment and before grading.
- A rolled-back move produced zero reviews and no changes to the document versions of A, C or U.
- With workflow paused, both eligible-order pages changed. With indexing paused, workflow recorded the reverse move while the prior pages remained readable. Each subscriber caught up on resume.
- A workflow subscriber with durable progress resumed against a slot retained before the moves. Both arms recorded exactly A01→C01, C01→A01, A01→C01. This exercises reconnect with older retained data. PostgreSQL suppresses already-applied changes before the workflow trigger; the test does not deliver the same callback twice.
- All page comparisons include the full ordering and priorities. The active generation and U's version remained stable.

The workflow effect is a PostgreSQL work item. An external HTTP effect would require a separate delivery and idempotency contract. This reference uses a subscriber database per consumer, and paused replication slots retain WAL. Throughput, storage growth, failover and schema evolution were outside this workload. The indexing declaration currently requires adapter-specific trigger discovery on the subscriber. Both implementations are development references. This run measured behavior only.

## Reproduce

Build both [inherited page hosts](../controlled/README.md#reproduce) at this revision. Use the pick-list Python requirements and run from the repository root, with fresh output directories:

```sh
p=cross-layer/order-fulfillment/pick-list/external-publication
PYTHONPATH=. "$py" "$p/independent-consumers/verify.py" "$hosts" "$binaries" /tmp/consumer-results
PYTHONPATH=. "$py" "$p/line-routing/verify.py" "$hosts" "$binaries" /tmp/retained-results
```

The final run uses [SDK cb45a558](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-cb45a558). Its PostgreSQL update trigger enqueues both sides of a move in one sorted operation. Replica-trigger enrollment remains tracked in [Cohesive #614](https://github.com/cohesivesystems/cohesive/issues/614).

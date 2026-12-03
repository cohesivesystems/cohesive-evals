# Warehouse broker delivery

[Task #94](https://github.com/cohesivesystems/cohesive-evals/issues/94) requires reservation changes from the existing PostgreSQL writer to flow through the warehouse Kafka API. [Frozen protocol](protocol.md) · [Paired results](evidence/results.json)

## Implementation comparison

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Capture | Trigger stores old/new logical line images and a stable event UUID in the writer's transaction. Binds the physical conventional line ID. | Same trigger and wire contract; binds the Cohesive reservation ID and local partition. |
| Delivery | One Npgsql relay reads pending events and uses Confluent.Kafka to publish. Two consumer groups each atomically insert an inbox ID and apply the event to their local PostgreSQL projection. Broker offset commit follows the database commit. | Same transport, relay and consumer code. The subscriber maps the logical image to its storage columns. |
| Indexing | Existing EF query, conventional dirty-location trigger and index worker. | Existing typed relation, relation-derived routing, SDK index worker and replica-trigger enrollment. |
| Workflow | Existing fulfillment review trigger records a committed reassignment. | Same. |

The Kafka record key is the stable event UUID. Values expose old/new line ID, order ID, SKU and quantity. The fixture uses one partition, one relay, and fixed line identity, so the UUID key suffices for the tested ordering. Multi-partition ordering would need a partition key for the reservation and separate event identity. Pending rows are selected independently of any numeric high-water mark, so a late commit with an earlier allocated ordinal stays eligible.

## Recovery evidence

The grader stops the review group, pauses the publisher after broker acknowledgment, verifies the source progress is still uncommitted, and kills that process. A fresh producer publishes the same event again. The grader reads the broker log independently to check distinct offsets for the same UUID and verifies all four distinct committed line changes, including the initial quantity update. Both groups see the same logical history. The three committed moves produce three review items. Page checks include all 50 rows and priorities for A, C and U. The active alias and U's document version stay fixed.

The initial handoff uses a quiescent seeded writer. PostgreSQL replication still supplies other index inputs; reservation updates after cutover travel through the broker. This is a local development reference. The test covers single-node restart and duplicate delivery, and measures neither production availability nor throughput. Adding the broker mainly exercised shared delivery infrastructure; the earlier relation and worker pilots contain the indexing-specific implementation differences.

## Reproduce

Build the [inherited hosts and pages](../controlled/README.md#reproduce) using this branch's packages. Use the pick-list Python requirements and the protocol's pinned broker image. From the repository root:

```sh
p=cross-layer/order-fulfillment/pick-list/external-publication/broker
dotnet restore "$p/worker/Delivery.csproj" --locked-mode
dotnet publish "$p/worker/Delivery.csproj" --no-restore -c Release -o /tmp/warehouse-delivery
PYTHONPATH=. "$py" "$p/verify.py" "$hosts" "$binaries" /tmp/warehouse-delivery /tmp/fresh-broker-observations
```

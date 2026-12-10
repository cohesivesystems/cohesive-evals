# Warehouse broker delivery

[Task #94](https://github.com/cohesivesystems/cohesive-evals/issues/94) requires reservation changes from the existing PostgreSQL writer to flow through the warehouse Kafka API. [Frozen protocol](protocol.md) · [Paired results](evidence/results.json)

## Implementation comparison

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Capture | Trigger stores old/new logical line images and a stable event UUID in the writer's transaction. Binds the physical conventional line ID. | Same trigger and wire contract; binds the Cohesive reservation ID and local partition. |
| Delivery | One Npgsql relay reads pending events and uses Confluent.Kafka to publish. Two consumer groups each atomically insert an inbox ID and apply the event to their local PostgreSQL projection. Broker offset commit follows the database commit. | Same transport, relay and inbox. The subscriber converts the wire image to a Reservation. The SDK applies it through the host’s existing PostgreSQL mapping in the inbox transaction. |
| Indexing | Existing EF query, conventional dirty-location trigger and index worker. | Existing typed relation, relation-derived routing, SDK index worker and replica-trigger enrollment. |
| Workflow | Existing fulfillment review trigger records a committed reassignment. | Same. |

The Kafka record key is the stable event UUID. Values expose old/new line ID, order ID, SKU and quantity. The fixture uses one partition, one relay, and fixed line identity, so the UUID key suffices for the tested ordering. Multi-partition ordering would need a partition key for the reservation and separate event identity. Pending rows are selected independently of any numeric high-water mark, so a late commit with an earlier allocated ordinal stays eligible.

## Recovery evidence

The grader stops the review group, pauses the publisher after broker acknowledgment, verifies the source progress is still uncommitted, and kills that process. A fresh producer publishes the same event again. The grader reads the broker log independently to check distinct offsets for the same UUID and verifies all four distinct committed line changes, including the initial quantity update. Both groups see the same logical history. The three committed moves produce three review items. Page checks include all 50 rows and priorities for A, C and U. The active alias and U's document version stay fixed.

In the mapped-writer run, Kafka offsets 3 and 4 contain the same event. Independent SQL reads at the surrounding fences found version 1 before and version 2 afterward in both the indexing and workflow databases. [Released SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f38efb91)

The initial handoff uses a quiescent seeded writer. PostgreSQL replication still supplies other index inputs; reservation updates after cutover travel through the broker. This is a local development reference. The test covers single-node restart and duplicate delivery, and measures neither production availability nor throughput. Adding the broker mainly exercised shared delivery infrastructure; the earlier relation and worker pilots contain the indexing-specific implementation differences.

## Reproduce

Build the [inherited hosts and pages](../controlled/README.md#reproduce) using this branch's packages. Use the pick-list Python requirements and the protocol's pinned broker image. From the repository root:

```sh
p=cross-layer/order-fulfillment/pick-list/external-publication/broker
dotnet publish "$p/worker/Delivery.csproj" -c Release -p:RestoreLockedMode=true -o /tmp/warehouse-delivery/ef
dotnet publish "$p/cohesive-worker/Delivery.csproj" -c Release -p:RestoreLockedMode=true \
    -p:HostSource="$hosts/cohesive/src/Fulfillment.Application" \
    --configfile "$hosts/cohesive/NuGet.config" -o /tmp/warehouse-delivery/cohesive
PYTHONPATH=. "$py" "$p/verify.py" "$hosts" "$binaries" /tmp/warehouse-delivery /tmp/fresh-broker-observations
```

## Delivery protocol verification

The [finite model and deterministic scenarios](verification/Program.cs) cover one ordered consumer, two distinct events and a three-record log containing one duplicate. The initial version is relative to an existing replica row. Database claim and image commit are atomic. A crash can clear the acknowledgment at any point, and an acknowledgment requires a committed delivery. Exhaustive exploration closes all nine reachable states and 27 edges under those assumptions. This is a safety result for the model. The live broker trial above checks the database and transport realization separately.

Cohesive Simulation executes 64 seeded schedules of 32 actions. Cohesive Assurance checks version equality with the number of distinct claimed events after every step. Removing duplicate suppression produces a three-action counterexample, also caught by Assurance. [Recorded result](evidence/protocol-model.json)

To reproduce, download the package assets from the linked SDK release to one directory, then run from this directory:

```sh
dotnet restore verification/Protocol.csproj --source "$feed" --source https://api.nuget.org/v3/index.json
dotnet run --no-restore --project verification/Protocol.csproj
```

After the original recovery gates, both live conditions ran seed 9701 through the real broker. Across 24 steps it interleaves eight new quantities and sixteen late redeliveries chosen from the earlier history. After every fence the grader reads both subscriber databases directly. An old delivery must preserve the latest order and quantity. The final ledger must still contain only the three reassignment reviews. The mapped rows must also retain the expected revision.

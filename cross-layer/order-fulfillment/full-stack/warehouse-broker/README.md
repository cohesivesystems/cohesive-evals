# Deliver warehouse changes through Kafka

This branch inherits the three qualified outbox applications. Each warehouse starts with its actual PostgreSQL data, promoted Elasticsearch alias and independently checked reviews 3, 4 and 5. Cold restore checks both ordered pages, all three original review IDs and H at version 1. All arms have the same pinned Confluent.Kafka client package and a private single-partition Kafka-compatible broker. Native arms use SDK 38df5706.

The new grader reads broker records at explicit offsets without advancing either consumer group. It checks the JSON envelope against the committed writer row, both whole ordered pages, independent subscriber pauses, stable review history and the unrelated document version. For the reference crash check it holds a PostgreSQL table lock that prevents recording relay progress, observes broker acceptance and kills the actual host. Recovery must publish the same event at another offset and create just one new review.

[Issue #140](https://github.com/cohesivesystems/cohesive-evals/issues/140) · [Author packet](task.md) · [Broker verifier](verify_broker.py)

## Results

| Arm | Reported tokens at cutoff | Fresh session | Development reference |
|---|---:|---|---|
| Conventional | 124,749 | Empty patch, no Kafka record | Passed |
| Cohesive | 123,571 | Empty patch, no Kafka record | Passed |
| Cohesive + semantic MCP | 132,331 | Empty patch, no Kafka record | Passed |

The matched budget stopped all three sessions at the first usage report above 100,000 tokens, including cached inputs. Existing producer and consumer interfaces still worked. The independent broker reader observed an empty topic after the committed move. The frozen sessions provide no comparative productivity result.

The development references share the Confluent.Kafka relay and subscribers. The relay records progress in PostgreSQL after the broker acknowledges the send. Each subscriber uses its own group and retains the source event ID before committing its offset. Search enqueues the touched locations atomically with its receipt. Reviews durably stage the two line images, then the inherited review worker applies its existing decision. Conventional retains its Npgsql reader and Cohesive retains the typed relation and PostgreSQL placement. This pilot compares carrying over the applications and exercising the broker boundary.

On all three real warehouses, the same event appeared at offsets 0 and 1 across the forced crash. Reviews 3, 4 and 5 survived cutover. Three committed moves created reviews 7, 8 and 9. Twelve additional seeded redeliveries at new offsets left all three document versions and all reviews unchanged. Both broker groups committed offset 16. The complete A and B pages matched the independent oracle and H remained at version 1. The single-partition run used one relay, a serial SQL writer and a quiescent cutover.

Two verifier unit tests pin malformed-event classification and offset parsing. Both native references ran the [retained subscriber model](https://github.com/cohesivesystems/cohesive-evals/pull/97) on SDK 38df5706. Bounded exploration covered nine reachable states and 27 edges. Simulation ran 64 seeded schedules of 32 steps, and Assurance rejected the planted duplicate-effect implementation.

[Relay and subscribers](reference/WarehouseBroker.cs) · [Cutover transaction](reference/cutover.sql) · [Cosmos source evolution](https://github.com/cohesivesystems/cohesive-evals/issues/142)

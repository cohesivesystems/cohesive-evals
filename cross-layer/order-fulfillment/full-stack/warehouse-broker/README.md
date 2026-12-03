# Deliver warehouse changes through Kafka

This branch inherits the three qualified outbox applications. Each warehouse starts with its actual PostgreSQL data, promoted Elasticsearch alias and independently checked reviews 3, 4 and 5. Cold restore checks both ordered pages, all three original review IDs and H at version 1. All arms have the same pinned Confluent.Kafka client package and a private single-partition Kafka-compatible broker. Native arms use SDK 38df5706.

The new grader reads broker records at explicit offsets without advancing either consumer group. It checks the JSON envelope against the committed writer row, both whole ordered pages, independent subscriber pauses, stable review history and the unrelated document version. For the reference crash check it holds a PostgreSQL advisory lock on the relay progress commit, observes broker acceptance and kills the actual host. Recovery must publish the same event at another offset and create just one new review.

[Issue #140](https://github.com/cohesivesystems/cohesive-evals/issues/140) · [Author packet](task.md) · [Broker verifier](verify_broker.py)

# Move the warehouse source to Cosmos

Each arm inherits the results of its own broker run. The four-store admission restores the PostgreSQL warehouse, Elasticsearch snapshot, topic records and committed offsets, and all 3,554 Cosmos documents in two logical partitions. It checks the original six review IDs and the complete A/B pages before authoring. The local Cosmos NoSQL emulator uses gateway mode with a fixture-only certificate.

The external writer conditions its same-partition transaction on a real line ETag. Both old and new associations travel in an immutable outbox document. The topic, envelope and key are unchanged. Independent checks cover rollback, stale writes, exact records at separate offsets, old review identity, independent consumer pauses, an interleaved lower event ID in the other partition, complete pages and shuffled redelivery of old records. The matched author budgets and independent-store isolation carry forward.

The published Cohesive Cosmos adapter uses SDK 38df5706. Its 12 storage-commit conformance cases ran on the pinned emulator with zero skips, including receipt reconciliation after restart. The source contract and checker are frozen before development sessions. [Issue #142](https://github.com/cohesivesystems/cohesive-evals/issues/142) · [Source contract](cosmos-contract.md) · [Task](task.md) · [Independent grader](verify_source.py)

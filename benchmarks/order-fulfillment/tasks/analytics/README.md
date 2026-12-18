# Historical shipment and backlog reporting

[Issue #116](https://github.com/cohesivesystems/cohesive-evals/issues/116) · [Product contract](task.md) · [Independent oracle](report_oracle.py) · [Integration and fuzz checks](verify_reports.py)

Application histories fork after warehouse reassignment. They retain three reviews and three externally published picking pages. The later integration branches provide the shared harness and current native SDK. Each checkpoint adds only the external writer schema and business facts. All three warehouses cold-restored; each prior review identity and each published page version survived.

The oracle uses Python's IANA zone database, a complete deduplicated event ledger and independent per-order arithmetic. Los Angeles has two different local 01:30 deadlines on the fall-back day. The Tokyo and UTC sites exercise a different day boundary and empty denominator. Checks include a rolled-back change, a late shipment at the exact deadline, duplicate delivery, five randomized delivery batches, restart, untouched warehouse pages and a second clean deployment with the same facts inserted in reverse order. The native arms share the same source and SDK. All three authoring sessions retain the preceding budgets.

## Results

Only the fresh Cohesive code-only submission passed. It wrote a PostgreSQL query using Npgsql and did not use Cohesive's relation model for the report. Both other fresh sessions submitted empty patches. This outcome establishes that one author met the task; it does not establish a benefit from typed relations or MCP.

For the post-session comparison the conventional application runs the same successful SQL. Both native applications use three typed relation readers sharing a repeatable PostgreSQL snapshot and compute the final metrics in C#. [The SDK change](https://github.com/cohesivesystems/cohesive/pull/625) carries finite instants through the existing exact temporal policy. Tests cover the two distinct instants at a repeated local time and a concurrent writer during a report snapshot. The native replays add explicit finite-domain constraints and ordinal text views. They fetch the warehouse's contributing rows into application memory. The SQL version aggregates inside PostgreSQL; this study has no throughput or production-scale memory measurement.

All three replays matched the nine site/day reports after the corrections, 40 seeded deliveries and clean reconstruction, preserving prior review identities and picking-page versions. Each native bounded model explored 27 states and 189 edges, passed 64 deterministic 32-step schedules, and detected a duplicate confirmation incorrectly reducing held backlog twice.

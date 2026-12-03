# Historical shipment and backlog reporting

[Issue #116](https://github.com/cohesivesystems/cohesive-evals/issues/116) · [Product contract](task.md) · [Independent oracle](report_oracle.py) · [Integration and fuzz checks](verify_reports.py)

Application histories fork after warehouse reassignment. They retain three reviews and three externally published picking pages. The later integration branches provide the shared harness and current native SDK. Each checkpoint adds only the external writer schema and business facts. All three warehouses cold-restored; each prior review identity and each published page version survived.

The oracle uses Python's IANA zone database, a complete deduplicated event ledger and independent per-order arithmetic. Los Angeles has two different local 01:30 deadlines on the fall-back day. The Tokyo and UTC sites exercise a different day boundary and empty denominator. Checks include a rolled-back change, a late shipment at the exact deadline, duplicate delivery, five randomized delivery batches, restart, untouched warehouse pages and a second clean deployment with the same facts inserted in reverse order. The native arms share the same source and SDK. All three authoring sessions retain the preceding budgets.

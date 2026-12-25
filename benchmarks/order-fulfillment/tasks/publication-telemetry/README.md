# Publication telemetry

[Request](task.md) · [Fresh author comparison](../../campaigns/publication-telemetry-361/README.md) · [Issue #361](https://github.com/cohesivesystems/cohesive-evals/issues/361)

This extension starts from the passing [fractional migration](../online-quantity/README.md) in each configuration. The [checkpoint builder](checkpoint.py) saves the exact upgraded source, PostgreSQL dump and Elasticsearch snapshot after the inherited restart, transfer and scan checks. The legacy public alias and the Cohesive generation alias survive together. Each author and grader receives an independent restore. The frozen v1 sequence and earlier grades stay unchanged.

## Independent observations

The [gateway](collector.py) runs in a separate, isolated container on loopback. The application gets its search URL and collector URL only at grading time. The grader reads the actual search alias directly on port 9200 and invokes the picker over HTTP. The gateway records each physical single-document replacement and collector attempt in a private ledger. It rejects one selected replacement with 503 after 350 ms, before forwarding. This distinguishes a measurement starting on the final attempt from one spanning the retry. A collector fault independently checks export replay.

The [grader](telemetry.py) exercises the following cases on an already active publication.

1. Reject a negative stock correction and roll back a scanner transaction. Require silence and check the inherited precise split.
2. Submit concurrent sampled API edits. A line drops from 1,000 to 999 thousandths at one location and stock drops to 999 at another. Fail the first line publication. Require both independently ranked pages, including an empty stock-out page.
3. Restore both quantities with direct, transaction-scoped scanner writes. Fail the first stock publication. New source versions and trace contexts must appear on the corresponding records.
4. Change stock at a third location with sampling off. Reject its first export. Require exactly the same metric on retry, no trace fields and a single successful search replacement.
5. Count all PostgreSQL user-table scan entries over startup and the sparse workload using the #359 accounting. Only complete, timely observations earn a budget grade. The allowance remains 48,000.

The gateway compares event order and the exact counts of failed attempts. The source time is measured before invoking the scanner or HTTP client. Allow 250 ms for process launch, clock skew and network overhead, with a separate 330 ms minimum on delayed cases. This bound catches missing retry time but cannot distinguish small errors in fast records. The ledger checks the correlation envelope and exact bounded labels. This is an HTTP+JSON benchmark, with no requirement for a particular tracing SDK, OTLP transport, or SQL implementation. It does not cover merged edits at one site, sustained collector outage or crash recovery during export.

## Calibration

Run `python3.13 -m unittest discover -s .` here. Mutation tests reject unbounded dimensions, mismatched source identifiers, missing or duplicated records, invalid timing, premature export, trace leakage and inconsistent retry data. Live wire controls use the real application with its search URL redirected and **grader-generated** valid telemetry. They establish the oracle, proxy, restore and search retry path only. Author grades never invoke the synthetic exporter. Build and migration precede the timed observation window. Startup and named behavioral failures are separate outcomes. Infrastructure errors stop the slot for investigation.

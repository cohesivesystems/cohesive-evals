# Publish shippable quantity

[Issue #129](https://github.com/cohesivesystems/cohesive-evals/issues/129) · [Author contract](task.md) · [Warehouse verifier](verify_view.py)

The [Lean/Rust reference](lean-rust/SUBMISSION.md) qualifies the same dispatch schedule on a carried PostgreSQL checkpoint using transactional publication. Its maintainer run is separate from the authoring trials.

Three participants inherited an order with one unit authorized and two remaining, plus an unrelated unheld order with four units. The host offered logical PostgreSQL replication and a fixture-only position key. The first successful read must contain the carried value. Each committed writer change has a three-second visibility deadline.

All three fresh participants reached the token cap and returned 404 for the carried order's new endpoint. The conventional author submitted the trigger-backed projection store but left it unwired. Both native submissions made no application change.

The completed conventional reference wires the author's store into startup, HTTP and the operator command. The native references reuse the existing Cohesive rooted projection and PostgreSQL rows worker from the earlier development pilot. With the default one-second inactivity interval, an update was visible just outside the three-second deadline. Using the existing replication-policy override with a 150-ms inactivity interval qualified both arms. This workload gives no general latency or CPU comparison.

All three references served the correct persisted baseline, handled lifecycle and rolled-back writer changes, and passed 24 seeded committed writer updates. The unrelated PostgreSQL tuple version stayed fixed. Removing the published control row preserved its source, and two explicit resyncs restored the published results across restart. The verifier treats startup first-read correctness separately from subsequent update freshness.

Each native reference also checked a 12-state, 84-edge bounded publication and resync model, ran 64 deterministic schedules of 32 steps using Simulation and Assurance and caught a planted progress-without-write defect. The live checks separately exercised actual commit, publication, source-preserving data loss and recovery.

Use repair.py to reconstruct the references. Run verify_view.py against a checkpoint archive with the matching arm name.

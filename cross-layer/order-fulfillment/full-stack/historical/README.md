# Picking during historical load

[Issue #106](https://github.com/cohesivesystems/cohesive-evals/issues/106) · [Author packet](task.md) · [Workload and independent oracle](fixture.py) · [Live checks](verify.py)

Each arm carries its own frozen previous database and qualified working application. The evaluator runs the entire 120-order ranked workload, preserves its final state, and stages 1,024 immutable warehouse tickets for existing orders. Exactly 256 are packed. The rest are cancelled. Both Cohesive applications expose the same existing pick relation as a named property so the host-side exporter can include it for semantic inspection. The exporter's extra registration is isolated to the MCP host.

The grader checks slow and fast operating rates, live reads, an independently counted atomic progress boundary, a durable pause, restart, duplicate controls, a cold final page and the retained legacy credit. The 16, 4 and 128 rows/s settings and 60-second completion limit are development qualification operating points. They do not estimate production capacity.

Run `python3 -m unittest test_fixture` and `python3 verify.py WORK evidence/ARM REPORT`. The pre-feature negative control returns 404 on the invalid-rate check, which requires 400. Each author gets a new session using the preceding stage's model and budget rules.

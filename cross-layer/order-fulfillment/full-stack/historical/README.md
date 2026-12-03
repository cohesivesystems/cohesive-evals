# Picking during historical load

[Issue #106](https://github.com/cohesivesystems/cohesive-evals/issues/106) · [Author packet](task.md) · [Workload and independent oracle](fixture.py) · [Live checks](verify.py)

Each arm carries its own frozen previous database and qualified working application. The evaluator runs the entire 120-order ranked workload, preserves its final state, and stages 1,024 immutable warehouse tickets for existing orders. Exactly 256 are packed. The rest are cancelled. Both Cohesive applications expose the same existing pick relation as a named property so the host-side exporter can include it for semantic inspection. The exporter's extra registration is isolated to the MCP host.

The grader checks slow and fast operating rates, live reads, an independently counted atomic progress boundary, a durable pause, restart, duplicate controls, a cold final page and the retained legacy credit. The 16, 4 and 128 rows/s settings and 60-second completion limit are development qualification operating points. They do not estimate production capacity.

Run `python3 -m unittest test_fixture` and `python3 verify.py WORK evidence/ARM REPORT`. The pre-feature negative control returns 404 on the invalid-rate check, which requires 400. Each author gets a new session using the preceding stage's model and budget rules.

## Authoring and repair

All three fresh sessions reached the token limit before editing any source. Conventional used 121,841 reported tokens in 27.1 seconds, Cohesive 114,993 in 22.5 seconds and Cohesive + MCP 128,270 in 23.8 seconds. The MCP author used the semantic learn tool. All three returned 404 for the first required invalid-rate response. Each frozen source delta, trace, final archive and grade is retained under evidence.

The separate conventional repair uses a PostgreSQL job row and an ASP.NET hosted worker. Each claimed batch writes assignments, lines and its progress in one statement. The 16 and 4 rows/s windows completed 92 and 24 tickets. The pause persisted at 120 through restart. Both live stock changes reached the page in under 32 ms on this run. All 1,024 tickets were present once and the cold page matched the oracle. This is a single functional qualification under a local load. [Worker](repairs/HistoryImport.cs) · [Observed results](evidence/conventional/repaired-grade.json)

# Picking during historical load

[Issue #106](https://github.com/cohesivesystems/cohesive-evals/issues/106) · [Author packet](task.md) · [Workload and independent oracle](fixture.py) · [Live checks](verify.py)

[Lean/Rust qualification](lean-rust/SUBMISSION.md) carries its own ranked database through the same schedules and a deferred commit abort.

Each arm carries its own frozen previous database and qualified working application. The evaluator runs the entire 120-order ranked workload, preserves its final state, and stages 1,024 immutable warehouse tickets for existing orders. Exactly 256 are packed. The rest are cancelled. Both Cohesive applications expose the same existing pick relation as a named property so the host-side exporter can include it for semantic inspection. The exporter's extra registration is isolated to the MCP host.

The grader checks slow and fast operating rates, live reads, an independently counted atomic progress boundary, a durable pause, restart, duplicate controls, a cold final page and the retained legacy credit. The 16, 4 and 128 rows/s settings and 60-second completion limit are development qualification operating points. They do not estimate production capacity.

Run `python3 -m unittest test_fixture` and `python3 verify.py WORK evidence/ARM REPORT`. The pre-feature negative control returns 404 on the invalid-rate check, which requires 400. Each author gets a new session using the preceding stage's model and budget rules.

## Authoring and repair

All three fresh sessions reached the token limit before editing any source. Conventional used 121,841 reported tokens in 27.1 seconds, Cohesive 114,993 in 22.5 seconds and Cohesive + MCP 128,270 in 23.8 seconds. The MCP author used the semantic learn tool. All three returned 404 for the first required invalid-rate response. Each frozen source delta, trace, final archive and grade is retained under evidence.

The separate conventional repair uses a PostgreSQL job row and an ASP.NET hosted worker. Each claimed batch writes assignments, lines and its progress in one statement. The 16 and 4 rows/s windows completed 92 and 24 tickets. The pause persisted at 120 through restart. Both live stock changes reached the page in under 32 ms on this run. All 1,024 tickets were present once and the cold page matched the oracle. This is a single functional qualification under a local load. [Worker](repairs/HistoryImport.cs) · [Observed results](evidence/conventional/repaired-grade.json)

Both native post-session repairs reuse the warehouse writer and control worker. This task imports external facts into the writer's assignment and line tables; the existing Cohesive generation publisher manages derived targets. The native applications still compute eligibility through their typed relation. Their bounded read budget increased from 120 to 1,144 for this workload. Both passed the operating, restart, ledger and cold-page checks. The two runs completed 92 tickets each in the 16/s window and 25 each in the 4/s window. Observed live change visibility was 31–39 ms.

A separate [database fault test](commit_fault.py) aborted an in-flight commit at its deferred assignment constraint. All three repaired applications showed zero assignments, lines and matched tickets after the abort. Each restarted, finished at 1,024 and matched every ticket exactly once. The [native Simulation Assurance model](ImportSimulation.cs) explored 11 abstract states and 55 edges, exercised 64 deterministic 32-action schedules per native arm, and detected a missing line at acquire/commit. The model abstracts away rate and SQL execution. The timed application and database tests exercise those separately.

[External-store continuation](https://github.com/cohesivesystems/cohesive-evals/issues/108)

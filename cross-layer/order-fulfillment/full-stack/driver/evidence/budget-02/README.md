# Cancellation and ranked picking budget rehearsal

## Pinned before dispatch

Run the [cancellation](../../../remainder/task.md) and [ranking](../../../ranked/task.md) requests on the merged driver at `ef1f9e511fe70d4cc3dfba28589888c77ea30d47`. Use one fresh turn per task and arm with gpt-6.2-sol, Codex CLI 0.169.0, .NET SDK 10.0.402, the original script and database fixtures, and Cohesive **75fecb77** for both tasks including its semantic tools. The earlier b38e6b49 release lacks the PostgreSQL local transition type used by the qualified cancellation reference.

Use the [60,000 uncached-input-plus-output trial](../../CALIBRATION.md) with a 45-minute ceiling. Stop on the first crossing and count overshoot. Record total, cached input, output, elapsed seconds, completed shell and MCP calls, whether source changed, whether instructions were supplied, submitted test outcomes and independent grades separately. A missing or broken test suite cannot be inferred from the HTTP grade. Treat environment failures separately and do not repair submissions.

Start each task independently from the archived, qualified parent. Cancellation inherits one shipped unit, two outstanding, one released and seven available. Ranking inherits the reference cancellation, one shipped, two cancelled and nine available. The new cancellation attempts are never used to start ranking. This isolates the cost of each request. It cannot measure cumulative success. Use identical code and archive bytes for the two native arms, with the semantic server accessible only to the MCP arm.

Use the [serial, race and restart grader](../../../remainder/grade.py) and [complete-page grader](../../../ranked/qualify.py). Retain the offline release checks and verify cancellation on ranked submissions. Use provided migrations, recording any evaluator inference about an undocumented invocation. Report completion and verification opportunities before interpreting the budget. No framework ranking or cost inference from a single turn.

Run all three arms on separate disconnected containers per task, completing cancellation before launching ranking. Timing is descriptive because concurrent sessions share host resources.

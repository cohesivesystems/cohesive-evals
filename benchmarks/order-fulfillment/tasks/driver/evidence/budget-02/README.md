# Cancellation and ranked picking budget rehearsal

**Five submissions passed independent checks. Three sessions finished within budget.** All five submitted test suites also passed on clean restores. The other submission built but failed at startup. See the [audit report](report.json) and [reproduction guide](REPRODUCE.md).

| Task | Arm | Counted / gross tokens | Output | Seconds | Shell / MCP | Stop | Instructions | Independent checks |
|---|---|---:|---:|---:|---:|---|---|---|
| Cancel remainder | Conventional | 33,009 / 645,873 | 9,433 | 235 | 18 / 0 | Finished | Yes | 310/310 |
| Cancel remainder | Cohesive | 60,122 / 993,498 | 13,416 | 324 | 21 / 0 | Cap | Missing | 310/310 with inferred switch |
| Cancel remainder | Cohesive + MCP | 63,415 / 628,023 | 6,412 | 150 | 14 / 2 | Cap | Missing | Startup failed |
| Ranked picking | Conventional | 32,642 / 490,754 | 7,519 | 178 | 11 / 0 | Finished | Yes | 15/15 |
| Ranked picking | Cohesive | 60,621 / 710,093 | 8,806 | 227 | 20 / 0 | Cap | Yes | 15/15 |
| Ranked picking | Cohesive + MCP | 43,660 / 724,748 | 8,011 | 197 | 16 / 1 | Finished | Yes | 15/15 |

Counted tokens include uncached input and all output. Gross includes cached input too. Tool counts include completed calls that returned errors. Times are rounded to the nearest second.

## What the cap interrupted

- **Cancellation.** Cohesive had run its Assurance, Simulation and live integration tests. We inferred `--migrate=true` from the source to grade it. Both working submissions also passed 18 eligibility checks and a forced rollback followed by restart, retry and duplicate delivery.
- **Cancellation with MCP.** The [patch](remainder/cohesive-mcp/submission.patch) changed the domain and mapped a new column without a migration, endpoint or test suite. The [original grade](remainder/cohesive-mcp/grade.json) says setup. A [second clean restore](remainder/cohesive-mcp/startup.json) confirmed a schema mismatch on startup. No cancellation assertions ran. Two MCP calls completed, which alone cannot explain the outcome.
- **Ranked picking.** Cohesive had already passed its suite and documented the commands when interrupted. All three submissions passed whole-page checks over 120 orders, including a Unicode cutoff tie, individual commits and restart. All retained the 310 cancellation checks.

All six frozen patches reconstructed exactly and passed 3,452 offline comparisons each on the inherited release behavior. Those comparisons do not exercise the new HTTP features.

## Budget decision

Keep 60,000 as a development setting. The previous 100,000 gross-token rule would have stopped every observed trace at update five or six. The trial allowed 15–26 updates, but three turns still crossed the cap by 122–3,415 tokens. None hit the wall limit.

Before a scored run, compare a larger common cap on fresh repetitions with these same inputs. Track completed instructions, successful test runs and independent behavior separately. Cache reuse varies, and a stopped trace cannot tell us whether more time would fix an incomplete implementation. One attempt per cell cannot establish a framework or MCP effect.

## Pinned before dispatch

Run the [cancellation](../../../remainder/task.md) and [ranking](../../../ranked/task.md) requests on the merged driver at `ef1f9e511fe70d4cc3dfba28589888c77ea30d47`. Use one fresh turn per task and arm with gpt-6.2-sol, Codex CLI 0.169.0, .NET SDK 10.0.402, the original script and database fixtures, and Cohesive **75fecb77** for both tasks including its semantic tools. The earlier b38e6b49 release lacks the PostgreSQL local transition type used by the qualified cancellation reference.

Use the [60,000 uncached-input-plus-output trial](../../CALIBRATION.md) with a 45-minute ceiling. Stop on the first crossing and count overshoot. Record total, cached input, output, elapsed seconds, completed shell and MCP calls, whether source changed, whether instructions were supplied, submitted test outcomes and independent grades separately. A missing or broken test suite cannot be inferred from the HTTP grade. Treat environment failures separately and do not repair submissions.

Start each task independently from the archived, qualified parent. Cancellation inherits one shipped unit, two outstanding, one released and seven available. Ranking inherits the reference cancellation, one shipped, two cancelled and nine available. The new cancellation attempts are never used to start ranking. This isolates the cost of each request. It cannot measure cumulative success. Use identical code and archive bytes for the two native arms, with the semantic server accessible only to the MCP arm.

Use the [serial, race and restart grader](../../../remainder/grade.py) and [complete-page grader](../../../ranked/qualify.py). Retain the offline release checks and verify cancellation on ranked submissions. Use provided migrations, recording any evaluator inference about an undocumented invocation. Report completion and verification opportunities before interpreting the budget. No framework ranking or cost inference from a single turn.

Run all three arms on separate disconnected containers per task, completing cancellation before launching ranking. Timing is descriptive because concurrent sessions share host resources.

# Shared environment pilot

**Adopt the prepared environment for the next trial. Keep the budget provisional.** The shared tools removed a recurring setup problem. The six pairs show no consistent token savings. [Report](report.json) · [Reproduction](REPRODUCE.md)

| Observation across six sessions | Control | Prepared |
|---|---:|---:|
| Missing shell tool in command output | 6 | 0 |
| Missing logging package during restore | 6 | 1 |
| Finished before cap | 3 | 4 |
| Supplied instructions | 3 | 5 |
| Submitted suite passed on a clean restore | 4 | 5 |
| Passed independent task checks | 5 | 5 |

Four prepared authors replaced the supplied entry point and passed their tests. MCP picking used [a shell script and Python](prepared/ranked/cohesive-mcp/submission.patch) instead. The remaining logging error came from an MCP cancellation reflection project under `/tmp`. Its starter restored successfully. Three prepared sessions also logged a controller rejection for an unsupported shell before command execution. Those attempts are outside completed-command counts.

### Counted tokens and independent outcomes

| Task | Arm | Control | Prepared |
|---|---|---:|---:|
| Cancellation | Conventional | 31,270 · pass | 60,255 · pass |
| | Cohesive | 60,449 · pass¹ | 55,056 · pass |
| | Cohesive + MCP | 60,593 · build failed | 60,002 · missing endpoint |
| Ranked picking | Conventional | 30,528 · pass | 26,449 · pass |
| | Cohesive | 47,539 · pass | 57,164 · pass |
| | Cohesive + MCP | 62,413 · pass¹ | 57,508 · pass |

Counts include uncached input and output through the first crossing. All counts above 60,000 indicate interruption. ¹ We inferred the migration switch from source. The MCP picking test invocation also came from the code. The MCP cancellation control had an inferred switch but failed before migration. No candidate was repaired.

- Cancellation passes cover 310 observations. The [MCP control](control/remainder/cohesive-mcp/grade.json) used nonexistent `TransitionDecisionKind.Accepted` and `.Rejected` members. The [prepared MCP session](prepared/remainder/cohesive-mcp/grade.json) exhausted its budget during discovery with an empty patch. The first balance read returned 404.
- All six picking submissions passed 15 whole-page and continuity checks plus 310 retained cancellation observations. All eleven buildable submissions passed 3,452 inherited offline comparisons apiece.
- The prepared Cohesive cancellation and picking suites both exercised Assurance and Simulation. The picking author first tried `PropertyCaseRunResult.Passed` and then corrected the check to use `Status`.

**Next experiment.** Keep these tools fixed and vary access to a short compiling example of transition outcomes and property results. Measure discovery output, time to first test and clean suite success. The original [transcript analysis](../transcripts/README.md) also found the invalid rejection member in both native partial-release sessions.

## Protocol before dispatch

Run one matched pair per arm and task as an environment check before committing to a repeated experiment. Use the [fixed-SDK checkpoints](../budget-02/README.md), gpt-6.2-sol, Codex CLI 0.169.0, .NET 10.0.402, Cohesive 75fecb77, and the same 60,000 uncached input plus output and 45-minute limits. Restore the qualified parent independently on every turn. Freeze submissions without repairs.

- **Control** uses the previous bare SDK image and sources.
- **Prepared** adds the verified Ubuntu tools, loopback psql defaults and a locked executable test project. The project includes a shared framework reference. No tests, business logic, task hints or Cohesive examples are supplied. Keep the prompt, source outside the new test directory, local NuGet feed, database and semantic tools fixed.

Run one batch of three isolated arms at a time. For cancellation run control then prepared. Reverse that order for ranked picking. Compare missing tools, restore diagnostics, source edits, budget stops, submitted tests and independent grades. Run the 310 cancellation checks, the 15 ranked checks, the inherited release oracle and retained cancellation on ranked applications. Record any inferred migration separately. A setup error is not a failed assertion.

This first pair checks whether the fixture works and is discoverable. It cannot identify an effect size, separate individual environment changes or rank frameworks. Do not change the SDK, budget or MCP behavior during this pilot.

## How the workspaces differ

The [author image](../../environment/Dockerfile) adds ripgrep, Python, unzip, jq and the PostgreSQL client to the pinned ARM64 .NET SDK. The database stays on the session's own loopback interface. Standard PostgreSQL environment variables let agents inspect its schema with psql. The read-only root, unprivileged account, disconnected network and host-owned semantic tools stay in place.

The [test project](../../environment/Fulfillment.Tests.csproj) points at the application and the installed ASP.NET shared framework. Each workspace gets a lock generated from its original local feed. The [placeholder](../../environment/Program.cs) exits 2 until replaced. Agents receive no examples or new instructions in the task packet.

All six [cold builds](environment.json) passed. Removing only the shared framework reference in three disposable cancellation copies reproduced the missing logging package in every arm. Restoring the reference and original lock made all three restore successfully on the bare SDK. [Negative control](negative.json) · [Reproduction](REPRODUCE.md)

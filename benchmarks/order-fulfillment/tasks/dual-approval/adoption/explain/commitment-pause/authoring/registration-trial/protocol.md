# Warehouse pause with registration and migration checks

Run four fresh maintenance turns against [the #355 ticket](../../task.md). Keep the original guide, budget notice, source-only / CLI / CLI / source-only order, GPT 6.2 Sol, image, controller and pre-upgrade application. Each turn has 60,000 uncached input plus output tokens or 45 minutes. Keep every first submission, including incomplete work, and give authors no grader feedback. Stop on infrastructure failure. Never replace a poor result.

## Changes from #355

Use [SDK ba3f5041](../export-preflight/registration/sdk.json) and its matching CLI. Both arms inherit [host registration and delivery command preparation](starter.patch) through their existing development export. Only the middle two slots have the CLI. No MCP. No task hints.

One explicit exception to the [original protocol](../../protocol.md) is the validation database. Give each turn a fresh, empty PostgreSQL instance on disconnected loopback. The validator login has read-only defaults and no schema, database or temporary-table creation grants. Keep the admin password, private checkpoint, provider ledgers, live warehouse and search fixtures outside the workspace. The SDK prepares the declared command against this empty catalog. No prior DDL executes. The check does not discover new commands, exercise migrations, or prove a command valid against a populated schema. A missing prerequisite can also produce an error.

Before dispatch, require all 27 reference schedules, the six original planted defects at their named assertions, a clean export and a rejected mixed positional command. The reference uses the original solution with only [host patch context](reference-host.patch) adapted to the starter. Keep all earlier fixtures, submissions and scores unchanged.

## What counts as a correction

- Inspect completed commands and output by ordinal. Record an actual diagnostic only if it was returned to the author. Distinguish compiler errors, registration, service binding and PostgreSQL preparation. Count a CLI help request separately from checking a project.
- Count a confirmed correction only after the author edits the implicated declaration and a later check passes that step. A changed code, an earlier blocker or a missing output is insufficient. Track repeated responses to the same cause once per session. Record fixes with no successful recheck separately. No credit for a defect that never surfaced or an evaluator repair.
- Separately assess the frozen application on 13 pause and 14 inherited schedules. Report passing, behavioral, blocked, unsupported and setup outcomes separately. An initial build or startup failure blocks the other 26. Record the first grade even if investigating a fixture problem later. Score the handoff and test additions under the original rubric.

## Matched measures

Use [#354](https://github.com/cohesivesystems/cohesive-evals/issues/354) as a diagnostic guide. Compare each slot against its own #355 counterpart. Report charged tokens, elapsed turn seconds, completed shell commands, missing outputs and visible sources. Meter overrun is not evidence of cost savings. Measure production file changes against each arm's own starter using git diff --no-index -U0 per file. Count new, changed and removed files, contiguous edit hunks and added/deleted lines. Keep tests, documentation, generated exports and SDK changes separate. Do not import Load Search-specific Roslyn labels, infer comprehension from reads or combine measures into a quality score.

Four new turns on a single task can demonstrate an observed correction. They cannot estimate a causal SDK effect. The SDK, starter wiring and validation fixture changed together.

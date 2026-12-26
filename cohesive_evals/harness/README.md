# Evaluation harness

[Codex](codex.py) and [Claude](claude.py) launch isolated authors, validate tool inventories
and enforce [token budgets](budget.py). Both use the [Docker and offline package helpers](sandbox.py).
[Activity](activity.py) classifies shell commands without retaining their contents.
[Scheduling](schedule.py) shuffles matched blocks independently of provider credentials.

[The discovery runner](../../benchmarks/sdk-discovery/trial.py) reads the
[experiment definition](../../experiments/sdk-discovery-v1.json). From the repository root,
print a schedule without starting a model.

```sh
python3.13 benchmarks/sdk-discovery/trial.py --models codex claude
```

The first design fixes the session deadline at 45 minutes and charges uncached input plus
output. Requested effort is optional. An omitted controller override makes the effective
level unknown. Compare providers separately. The integrated fulfillment campaigns keep
their original model, timing, token and checkpoint contracts.

Use the [HTTP client](../http_client.py) for direct host requests. Fulfillment's
[Docker grader](../../benchmarks/order-fulfillment/tasks/driver/grade_release.py) uses loopback
inside the candidate container. The trusted reference runs outside it. Keep raw case results
separate from the [evolution scorer](../evolution.py), which consumes normalized obligations.

## Timing the warehouse check

For a new Codex calibration, stage the original executable `check` with
[`check_timing.overlay`](check_timing.py) in a fresh directory. Record the directory's
`files()` mapping as `checkTiming` in the stage checkpoint. The
[warehouse driver](../../benchmarks/order-fulfillment/tasks/driver/author_session.py)
regenerates the two mounts and verifies their hashes before dispatch. Omitting the
field leaves historical launchers and receipts unchanged.

The read-only overlay adds a shell hook to the simple `/bin/sh` launcher while leaving
the source tree untouched. The images need Linux `/proc/uptime` and a `/bin/date`
that supports millisecond timestamps. Rehearse the actual check in each image before
authoring. The timer writes no command arguments, test output or markers on stdout.
It records start, exit, PID and clocks in bounded, container-local temporary storage.

`session.json` retains `checkTiming.invocations` with elapsed milliseconds, actual
exit code and the one-based index of the enclosing completed command. For example,
`./check || true` can record a failed check inside a successful shell command.
Reading the script or skipping it records no invocation. A missing exit leaves its
duration and status unset. Missing or ambiguous command attribution leaves the index
unset. Malformed evidence produces an unavailable diagnostic.

Some controllers announce a command after the check process has already started.
In this case `commandIndex` stays unset. A separate `exitCommandIndex` records a
possible link only if exactly one command is active at the measured exit and
contains a recognizable check invocation. No timestamps are shifted. Report
strict and exit-only links separately and preregister which ones a study uses.

These are participant-visible activity measurements. Treat a command's token count
as a snapshot of usage reported by that point. Never infer a suite's token cost from
it or use timing records as grading evidence. Replay the sealed check with fresh
services and grade product behavior independently.

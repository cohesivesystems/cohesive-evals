# Application map × runnable verification fixture

[Results and diagnosis](findings.md) · [Study plan](../../../../experiments/fulfillment-transfer-v4.json) · [Motivation](../transfer-03/command-review.md) · [Issue #270](https://github.com/cohesivesystems/cohesive-evals/issues/270)

The unit is one fresh Codex session. Three repeats of each task cross two
binary changes, for 24 attempts. All use the transfer-03 compact SDK
5e0d8be7 without MCP, the same business requests and verification prompt,
and the same 60,000 uncached input plus output threshold and 45-minute limit.
There are no reused author results.

| Cell | Inline [application map](map.md) | [Runnable tests](fixture/) |
|---|---|---|
| baseline | No | No |
| map | Yes | No |
| fixture | No | Yes |
| both | Yes | Yes |

The map adds navigation text directly to the business packet. Its input
tokens count. The fixture replaces the three-line runner, adds the two
offline package references and their lock, exercises the existing shipping
command with Assurance and Simulation, and checks an HTTP 404. It includes
a reusable process launcher with migration and restart support adapted
from transfer-03 compact partial-release repeat 1. No fixture contains an
answer for either task. A passing test command can reflect the starter alone.
Inspect the submitted changes separately for new task-specific assertions.

Each task has one fixed application and database across all cells. Partial
release begins at the qualified compact starter. Cancellation begins at
the qualified reference partial-release application and its advanced
pre-cancellation archive. Both receive the assigned test directory in place
of any prior tests. This isolates the intervention from parent variation.
It also changes cancellation's starting point relative to transfer-03.
Use fresh within-cohort comparisons only.

The harness shuffles six task/repeat blocks and then the four arms within
each block. Seed 2899 was selected before any dispatch for position balance.
Within each task each arm occupies three distinct positions. The outcome
measures are independent grades, participant test commands, stops, charged
and gross tokens, and net nonblank source and test LOC. Include budget stops
and failures in cost summaries. For each factor compare the mean of its two
enabled cells with the mean of its two disabled cells within task. Also
show individual cells and the joint change from baseline. Three trials per
cell support exploratory comparisons only.

## Replay

The complete report reads the original private session traces for package searches and startup errors. Only counts and flags are exported.

Use the original private [transfer-03 qualification inputs](../transfer-03/README.md)
and the pinned controller. The input builder checks the source and database
hashes and runs the supplied tests on clean restores. A new output root is
required. The second command consumes quota. Run one controller at a time.

```sh
export PYTHONPATH="$PWD"
driver=benchmarks/order-fulfillment/tasks/driver
root="$PWD/.benchmark-runs/transfer-04"
python3.13 "$driver/command_inputs.py" "$root" "$qualified"
python3.13 "$driver/transfer.py" "$root" "$root" "$exec_server" codex --commands
python3.13 "$driver/transfer_report.py" "$root" --commands
```

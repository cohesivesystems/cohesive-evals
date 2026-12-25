# Isolated lifecycle authoring driver

The [integration continuation](evidence/integrations-01/README.md) follows the same applications through partner reservations and payment decisions.

The [warehouse continuation](evidence/warehouse-01/README.md) carries ranked picking through historical import, publication and independent review delivery.

The [cancellation repeat](evidence/growth-02/README.md) compares SDK and MCP discovery against the original trial. The [60,000 growth-token rehearsal](evidence/growth-01/README.md) runs both tasks with cache-independent accounting and a shared SDK example.

See [budget calibration](CALIBRATION.md) for the trial limit and [cancellation and ranked picking](evidence/budget-02/README.md) for the six fixed-SDK runs. The [transcript analysis](evidence/transcripts/README.md) breaks down token use, tool calls and progress across 75 sessions. The [shared environment pilot](evidence/environment-01/README.md) tests an offline test project and common shell utilities. The [SDK discovery pilot](evidence/discovery-01/README.md) varies access to a [compiling offline example](COHESIVE-EXAMPLE.md) in that environment.

For a fixed pair without an author turn, run the [Lean/Rust and conventional
.NET replay](../../durability/lean-rust-paired). The experiment uses the
common HTTP recovery schedule, native effects audit and stock contention checks.

For matched durability trials, see the [recovery test command and replay evidence](../../durability/test-contract-01/README.md) and [Claude Code setup and comparison](../../durability/claude-01/README.md). The [native history audit](../../durability/native-history-01) also runs during every matched_durability.py grade. It uses the verified submission and original staged database. See the [Effect repeats](../../durability/effect-repeat-01) for examples.

See the [runnable example comparison](../../durability/example-01) for paired shell telemetry, setup failures, task outcomes and instructions for `--example`.

The [named policy comparison](../../durability/example-02) adds `--policies` for the published ASP.NET adapter and a revised `--example` with allowed and denied HTTP calls. New matched Cohesive turns include the named policy adapter, bounded Storage retry package, package guides, fixed core, observer and runnable example by default. Use `--guides-only` for the historical full guides without the example. To reproduce an earlier authoring command, add `--legacy-fixture` to its historical flags. Grading an existing output infers the original fixture from its manifest.

```sh
# New output directory. The first invocation spends one author turn.
python3.13 matched_durability.py cohesive "$provider" "$out"
python3.13 matched_durability.py cohesive "$provider" "$out" --grade-to "$out/evidence"
```

[Caller contract v1](../../durability/callers-01) varies trusted read and write grants in a separate host. The [shared-stock investigation](../../durability/shared-stock-01) and its [Storage rerun](../../durability/shared-stock-02) exercise overlapping admissions under the earlier sequential contract. [Concurrency contract v1](../../durability/concurrency-01) now adds simultaneous independent admissions with ample and scarce inventory to the [original five matched conditions](../../durability/concurrency-02) and [Temporal .NET](../../durability/concurrency-04). Earlier task packets retain their original grades.

### Token efficiency

The [efficiency comparison](../../durability/concurrency-07) uses the trusted input as its control.
New Cohesive turns default to `--experiment compact` with the trusted adapter, runnable restart
example, SDK index and one short guide. Automatic output clipping remains opt-in. Choose
`--experiment bounded` for full guides with clipping or `--experiment combined` for compact guides
with clipping. The [current recovery observer](../../durability/concurrency-08) is pinned at dispatch.
Archived dispatches without this pin keep their original observer.

### Trusted callers and restart example

Use `--experiment trusted` on the Cohesive author command to stage the [trusted caller preview](../../durability/concurrency-06).
This includes the updated ASP.NET adapter, SDK index, optional bounded command output and executable
Echo recovery example. The ordinary grade command infers the observer lock from the staged inputs.

### Cohesive discovery and recovery tests

The [24-turn experiment](../../durability/concurrency-05) adds optional public inputs to the current
Cohesive task. Use `--experiment discovery`, `--experiment scaffold` or `--experiment both` on the
author command. Use `--experiment control` for its original baseline. Grade without the flag using the frozen dispatch.

### Temporal .NET

Use `temporal-dotnet` for the conventional C# application with Temporal workflows and activities. The
driver supplies the pinned Temporal image used by `conventional-typescript`. It automatically starts
a fresh local server at `TEMPORAL_ADDRESS` for each case. See the [six-condition comparison](../../durability/concurrency-04)
for the offline restore step, matched commands and per-model token costs.

### Matched durability task versions

The [30-session comparison](../../durability/matched-02) used the original task. New
`matched_durability.py` turns with participant hooks receive **Failure injection v2**.
Only the first reserve fails. The same identity must retain its failure after restart,
and a different valid order must succeed before restart with the hook still enabled.
TypeScript authors also receive [listener guidance](../../durability/matched-02/ports).
Cohesive keeps evaluator-owned crash injection. The standard matched
grader accepts archived v1 tasks for replay. Keep v2 author results separate from v1.

### Matched durability outputs

- `grade.json` holds the independent HTTP and recovery cases.
- `tests.json` holds the participant suite result.
- `callers.json` records the independent authorization grade for new Cohesive caller-contract turns.
- `concurrency.json` records the separate ample and scarce inventory cases, receipts, outcomes and ledgers.
- `native.json` links to the same patch and dispatch by SHA-256. It contains fresh fulfillment and compensation observations, each with its own scheduler and database. These probes use no model calls.

The [committed effects audit](../../durability/concurrency-03) requires a completed workflow with multiple distinct completed activity requests on both paths. PostgreSQL must show exactly one debit on fulfillment and a debit followed by a separately committed refund on compensation. Result publication cannot substitute for a refund. A completed workflow with zero or one activity fails. Incomplete histories and setup or build failures leave compliance unverified. Older archives retain their activity-count verdicts. The audit checks transaction boundaries and scheduler history independently. It cannot attribute each SQL transaction to a particular activity.

Use `--matched-image` with a Codex TypeScript repeat to reuse the locally cached image from matched-01 and check the original inputs at grading. Claude TypeScript already uses that image. Supply the same options for authoring and grading.

The first participant packet asks a supervisor to release part of a held order. The three ordinary authoring shells receive only their own application and a local NuGet feed. Both Cohesive arms receive the identical source and verification libraries. The evaluator keeps the semantic exporter, MCP server, and grader outside those shells.

Run from the repository root after preparing the [MCP checkpoint](../mcp/README.md). Each output directory must be new.

```sh
driver=benchmarks/order-fulfillment/tasks/driver
python3.13 "$driver/participant.py" "$out/checkpoint/pair" "$out/arms" "$out/authoring"
python3.13 "$driver/isolation.py" "$out/authoring" "$out/authoring/isolation.json"
```

The first command restores and builds each application from its lockfile using a fresh NuGet cache in a disconnected .NET 10.0.402 container. The second checks the exact starting file manifest, verifies that the server and Semantics assembly are absent from the ordinary shell, and checks for unintended network routes and host mounts. The two Cohesive manifests are compared in full before either arm qualifies.

[Input hashes and cold-build results](evidence/) · [First task packet](partial-release.md) · [Driver acceptance criteria](https://github.com/cohesivesystems/cohesive-evals/issues/30)

These checks cover workspace preparation. A scored run also requires a verified agent-session tool inventory, an enforced session budget, a carried database and an independent grade.

### Persisted warehouse fixture

Before authors receive the task, the old hosts pack and hold order `legacy` with three units remaining. The evaluator archives each physical schema with `pg_dump -Fc`. Both Cohesive arms restore the very same archive. Conventional restores the equivalent data in its own schema. Each independently restored host returns the held order, rejects shipping one unit and preserves the row. See [the restore observations](evidence/inherited/report.json). The archives contain synthetic fixture data only.

From the repository root, regenerate with `PYTHONPATH=. python3 benchmarks/order-fulfillment/tasks/driver/inherited_database.py CONVENTIONAL_HOST COHESIVE_HOST NEW_OUTPUT` using the compiled checkpoint hosts. PostgreSQL writes archive metadata at dump time, so compare the recorded hashes when reusing the frozen archives and compare public observations when regenerating them.

### Model calibration

`agent_calibration.py WORKSPACE EXEC_SERVER OUTPUT [--mcp HOST_MANIFEST]` requires Python 3.11+, Codex 0.169.0 and the matching Linux exec-server binary. The model controller runs on the host. Only the Linux exec-server, public participant files and synthetic fixture model are exposed to the isolated participant. The controller checks the complete callable MCP inventory before inference. The remote command runs under external-sandbox mode inside non-root, read-only, network-disabled Docker. For MCP, pass the host-owned manifest generated by `mcp/mounts.py`. The server inspects the original fixture for this read-only calibration.

The two shell arms must return the exact working directory, Linux kernel name and pinned .NET version. The MCP arm must complete a semantic inspection through the real model controller. These checks establish tool availability. The driver can refresh a writable disposable source copy with `refresh.py AUTHOR TEMPLATE PUBLISHED BASE_MANIFEST LAUNCH_MANIFEST`. It executes the edited application and exporter in a separate non-root SDK container with networking disabled, sharing only ordinary sources, verified template files and locked packages. The semantic server reads the resulting bundle and checks input freshness. A failed build preserves the previous published bytes. [Isolated edit and restoration](evidence/semantic-refresh.json)

### Independent step-one oracle

`python3 -m unittest discover -s benchmarks/order-fulfillment/tasks/driver` checks the worked release example and all 468 outgoing command edges of the 26 reachable states for this three-unit fixture. Quantities include −1 through 4 and the maximum signed 32-bit integer. This finite check covers the specified sequential model. Test candidate binaries separately against the same expected outcomes, including concurrent writes, migration and restart.

For the participant-side database check, run `check_author_database.py WORKSPACES REPORT`. Each application cold-builds inside its isolated shell and reads the carried order through its own HTTP endpoint. PostgreSQL shares that shell's loopback interface. No database port is published on the host. [Observed state in all three shells](evidence/carried-database.json)

### Partial release, development run 01

| Arm | HTTP checks passed | Source changed | Reported total tokens | Cached input | Seconds |
|---|---:|---:|---:|---:|---:|
| Conventional | 33/33 | 4 files | 119,197 | 101,120 | 48.8 |
| Cohesive | 9/33 | 0 files | 103,218 | 88,192 | 34.7 |
| Cohesive + MCP | 9/33 | 0 files | 122,310 | 88,064 | 25.3 |

All three fresh turns stopped at the first usage notification of at least 100,000 total model tokens. The controller observes usage after inference, which accounts for the overrun. Repeated cached input counted each time. The time limit never bound. Each arm received the same application task and its own restored database. The MCP arm also received refresh instructions and the semantic tool schemas.

The conventional submission added a release command and idempotent startup migration. The evaluator used its `--migrate-only=true` switch twice around a host restart. Both Cohesive submissions retained the starting app and returned 404 for the requested release endpoint. No arm submitted new tests or the requested submission instructions. These public HTTP grades cover the worked example, rejection, readback, migration and restart. They do not establish complete deliverables or comparative efficacy. The small sample and input-heavy accounting matter when interpreting the outcome.

The [frozen evidence](evidence/partial-release-01/) contains the exact packets, starting manifests, source deltas, final database archives, controller events and independent observations. The oracle and fixture predate dispatch. The executable HTTP grader was written during the development run.

[TypeScript runtime preview](preview/README.md) describes the disconnected partial-release replay and remaining qualification work.

[GPT TypeScript authoring](../../campaigns/multi-model-preview-01/gpt-typescript-01) documents the isolated author driver, evidence and replay checks for the first three TypeScript sessions.

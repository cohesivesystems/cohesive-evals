# TypeScript recovery feasibility

[Issue #177](https://github.com/cohesivesystems/cohesive-evals/issues/177) separates recovery of a workflow from recovery of a fulfillment request. These probes run outside the author environments.

## Starting applications

In [all three controls](evidence/baseline), the uninterrupted order completed. For a second order the host returned 202. A PostgreSQL lock held the reservation insert while the evaluator verified that submission and debit had committed. It killed Node, released the lock and restarted against the same database without resubmitting.

Both original result URLs returned 404 on the first read after restart, including the completed control. The interrupted order was still Submitted, with two of five units available and no reservation. This is an immediate observation. It does not measure recovery over the full [qualification window](../protocol.md).

## Workflow smoke test

Each [recorded run](evidence/engines.json) started one workflow. Activity one appended a marker. Activity two killed the worker before writing its marker. A fresh worker registered the workflow and waited on the original ID without starting it again. Each completed with exactly one first marker followed by one second marker.

* Temporal TypeScript 1.28.0 used a local development server that stayed running across the worker kill.
* Effect 4.2.1 used ClusterWorkflowEngine with SingleRunner and PostgreSQL.
* Alchemy 2.0.0-beta.88 wrapped that same Effect engine with the Domain EffectCluster sagaEngine adapter in a separate database. This checks the adapter only. It does not exercise a deployed Alchemy application or an independent third scheduler.

The next test should wire durable admission and result lookup into the application, then interrupt it **after** an external write and **before** recording completion. The marker test leaves that duplicate-effect window, compensation and full protocol qualification open.

## Reproduce

From the order-fulfillment directory, use Docker, Python 3.13, Node and npm. The workflow probe installs the locked dependencies in a temporary directory and requires a local Temporal CLI. Recorded versions include Node 26.3.1 and Temporal CLI 1.10.2. Choose fresh output directories.

```sh
PYTHONPATH=../.. python3.13 durability/typescript/probe.py /tmp/fulfillment-controls
python3.13 durability/typescript/engines.py /tmp/workflow-recovery --temporal temporal
```

The controls record observations even when recovery fails. The workflow probe exits unsuccessfully on failed setup, a missed kill barrier, timeout or unexpected marker sequence. Inspect the worker logs in the output directory for diagnostics.

## GPT durability pilot

[Issue #179](https://github.com/cohesivesystems/cohesive-evals/issues/179) uses the [same task](task.md) across the three original TypeScript applications. Each author starts with a separate restore of the same database, including the held legacy order. This is a separate G0 development run, outside the four-task sequence. Only the existing PostgreSQL service and installed packages are available. That isolates recovery work under the current dependency locks and leaves native scheduler integration for a separate comparison.

Three fresh `gpt-6.2-sol` sessions completed under the existing 45-minute, 60,000 uncached-input-plus-output budget. The sessions overlapped. Each reconstructed submission passed without maintainer changes. Test counts include the inherited suite. No submitted tests were skipped.

| Submission | Independent cases | npm tests | Seconds | Charged tokens |
|---|---:|---:|---:|---:|
| [Conventional](gpt-01/conventional-typescript) | 11/11 | 14/14 | 258.7 | 31,090 |
| [Effect](gpt-01/effect) | 11/11 | 17/17 | 244.0 | 24,033 |
| [Alchemy](gpt-01/alchemy) | 11/11 | 18/18 | 309.0 | 47,533 |

All three authors built PostgreSQL-backed workers that poll for unfinished operations every 100 ms. Each transaction commits a business effect and its next phase together. All three [hook-free replays](evidence/replay) returned 200 for the completed control and the interrupted request after restart. The reservation count advanced from zero to one with two units still available. The starting hosts returned 404 and left no reservation.

The three conditions share the starting fulfillment module. These single runs show that GPT could implement the guarantees with that module and PostgreSQL. They provide no evidence of a framework ranking or the relative cost of native schedulers.

The [verifier](recovery.py) uses the existing protocol's schedule, receipt checks, ambiguous admission rule and capacity assertions. For each case it restores a fresh database, seeds independent orders and stock, and runs the migration twice. It reads committed business facts through a separate PostgreSQL connection at the hooks. A SIGKILL stops the Node API and worker together. Only a dropped admission is resubmitted before polling. Acknowledged operations must complete at the original URL within 120 seconds after readiness. A second kill tests retained identity, result and ledger. A separate case challenges five concurrent copies of one request, 1,000 identities, overflow, replay and conflict across restart.

This samples committed facts at specific boundaries. It cannot rule out transient duplicate effects between reads. Admission and publication hook placement also requires source review. The pilot does not qualify production disaster recovery or the full baseline regression suite.

From the repository root with the [same controller and Linux exec server](../../campaigns/multi-model-preview-01/gpt-typescript-01), set `binary` to the executable path. The first invocation below consumes quota. The second reconstructs the submitted patch, verifies recorded usage and runs grading and npm tests on separate restores.

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
arm=conventional-typescript
out=/tmp/new-durable-$arm
python3.13 author_typescript.py "$arm" "$binary" "$out" --durable
python3.13 author_typescript.py "$arm" "$binary" "$out" --durable --grade-to "$out/evidence"
```

To repeat the original lock-based control with no model call, run from the order-fulfillment directory. The probe applies each saved patch, migrates a fresh database and blocks the reservation insert externally. It sets no crash-hook variables. Compare the outputs to [the starting hosts](evidence/baseline).

```sh
PYTHONPATH=../.. python3.13 durability/typescript/probe.py /tmp/recovered-hosts --submissions durability/typescript/gpt-01
```

The [native scheduler comparison](native) starts again from the original fixtures with prescribed engine packages. Its results are separate from the PostgreSQL-only pilot.

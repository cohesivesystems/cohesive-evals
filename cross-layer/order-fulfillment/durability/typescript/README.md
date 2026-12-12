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

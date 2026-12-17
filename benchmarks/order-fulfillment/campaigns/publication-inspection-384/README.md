# PostgreSQL inspection during warehouse telemetry authoring

[SDK #1081](https://github.com/cohesivesystems/cohesive/issues/1081) · [Evaluation #384](https://github.com/cohesivesystems/cohesive-evals/issues/384) · [Baseline #375](../publication-context-375/README.md)

## Campaign status

Qualification passed. Five fresh sessions are pending approval to make the reviewed warehouse schema and synthetic sample available to the authoring model. No new grades or token readings have been collected.

[Baseline activity](../publication-execution-382/activities.csv) covers five #375 sessions. Mean charged tokens were 61,006 including 11,988 for SDK discovery and 4,500 for database probes. Gross usage averaged 1,004,445 including cached input. Four submissions passed the independent grader. The revised classifier separates inspection calls from custom probes, with identical historical output. Compare inspection plus residual probe costs and report mixed requests and opening cache credit separately.

## Controls

This comparison measures access to a static export during authoring. The CLI and MCP can display metadata and approved synthetic samples. They cannot run SQL, refresh after edits or see the independent evaluator. Across arms the model can still run application code against its own live disposable PostgreSQL instance.

The application packages, CLI and MCP guides, package snapshot, inherited stores, author packet, controller and task evaluator are frozen at the previous [pins](../publication-context-375/pins.json). For the treatment we applied only [the inspection change](https://github.com/cohesivesystems/cohesive/commit/0ab53e9c412f4514db0f25717e3b3940064f8c1d) to the ca46a6c4 source before publishing the two tools. This deliberately excludes the subsequent transaction helper from both arms. The MCP tool list gains database. No author hint was added.

[Metadata and sample provenance](inspection.json) records a deterministic schema export plus eight joined rows from distinct locations in the synthetic starter. The [exporter](export.py) selects samples by location and priority without reading evaluator scenarios. [Parity](parity.json) checks the inventory, a physical table, a view, the fixture and three unchanged SDK examples through both interfaces. An initial Elasticsearch readiness check timed out before grading during concurrent local work. The unchanged [reference](reference.json) passed on retry.

## Reproduction

Follow [#375](../publication-context-375/README.md#reproduction) for Python 3.13, PYTHONPATH, ORIGINAL and BINARY. Copy its trees, stages, packages.json and control into a fresh ROOT. Keep author runs and transcripts private. From an SDK source export of ca46a6c4 apply the diff from 53f164e7 to 0ab53e9c. Publish Cohesive.Sdk.Cli and Cohesive.Adapters.Mcp.Development in Release with Version=0.1.0-eval.ca46a6c4 under ROOT/tools using their project names. From this directory run the following.

```sh
python3.13 export.py "$ROOT" "$SDK"
python3.13 check_tools.py "$ROOT"
```

Grade the copied control with the original publication-telemetry grade(ROOT, "cohesive-mcp", ROOT / "control") using Path arguments. Save the result as ROOT/reference.json. Then run the following.

```sh
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" prepare "$ORIGINAL" 384
python3.13 ../publication-observation-1060/repeat.py "$ROOT" "$BINARY" batch 384
python3.13 ../publication-execution-382/activities.py "$OBSERVATION" "$CONTEXT" "$ROOT" > "$ROOT/activities.csv"
```

OBSERVATION and CONTEXT point to the private #1060 and #375 archives respectively. The activity reporter checks each patch and reconciles both token totals against the public trial rows.

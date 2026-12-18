# PostgreSQL inspection during warehouse telemetry authoring

[SDK #1081](https://github.com/cohesivesystems/cohesive/issues/1081) · [Evaluation #384](https://github.com/cohesivesystems/cohesive-evals/issues/384) · [Baseline #375](../publication-context-375/README.md)

## Five fresh trials

All five [new applications](results.csv) passed the live grader compared with four of five [previously](../publication-context-375/results.csv). Every author used database inspection, but all five still investigated the live database. The experiment did not demonstrate lower overall token use. These are small historical cohorts with different opening cache hits.

| Outcome | Before | With inspection |
| --- | ---: | ---: |
| Live grade | 4/5 | 5/5 |
| Participant tests passed unchanged | 4/5 | 2/5 |
| Median production LOC added | 168 | 161 |
| Median lines added under tests | 249 | 274 |
| Median passing scan entries | 13,613 | 13,672 |
| Mean model requests | 25.8 | 29.8 |
| Mean uncached input | 51,468 | 49,266 |
| Mean output | 9,538 | 11,486 |
| Mean cached input | 943,439 | 1,204,666 |
| Mean gross tokens | 1,004,445 | 1,265,418 |
| Mean author seconds | 243.5 | 290.7 |

All ten stopped at the 60,000 uncached-input-plus-output cap, checked at usage updates. Gross usage rose 26%, almost entirely from cached input. All five new trials received 10,112 cached tokens on their opening request. Only three of five baseline trials received that credit. Excluding opening input, mean charged usage rose from 54,653 to 58,444. The cap and cache differences limit any efficiency claim.

## Charged tokens by activity

Means per trial, rounded independently. Both classifications reconcile exactly to the published totals for each submission. [Original](original.csv) follows the prespecified rules. [Revised](revised.csv) applies a post-run sensitivity check symmetrically to both groups.

| Activity | Original before | Original after | Revised before | Revised after |
| --- | ---: | ---: | ---: | ---: |
| Opening | 6,353 | 2,308 | 6,353 | 2,308 |
| SDK discovery | 11,988 | 6,263 | 6,837 | 6,263 |
| Custom database probes | 4,500 | 2,999 | 14,426 | 7,157 |
| Database inspection tool | 0 | 2,341 | 0 | 2,341 |
| File inspection | 6,954 | 7,016 | 6,954 | 6,488 |
| Editing | 8,098 | 8,898 | 7,193 | 8,155 |
| Build and execution | 5,479 | 2,123 | 2,425 | 485 |
| Mixed | 13,908 | 20,620 | 13,091 | 19,373 |
| Unassigned | 3,726 | 8,183 | 3,726 | 8,183 |
| **Total** | **61,006** | **60,752** | **61,006** | **60,752** |

The earlier probe detector recognized only /tmp/warehouse-probe. We found database utilities named warehouse-db and warehouse-inspect, plus warehouse-sql and warehouse-query diagnostics. The [revised classifier](compare_activity.py) also counts those paths, including building and running the utilities. Some commands include other work such as reflection. Input goes to the preceding action batch and output to the current one. Different actions in one request remain mixed. The tool can be used even if its tokens appear entirely under mixed.

Combined probe and inspection usage **rose from 4,500 to 5,340** with the original rule and **fell from 14,426 to 9,498** under the revised rule. Direction depends on classification. Mixed and unassigned usage increased substantially. Do not interpret the revised difference as measured savings.

## What the authors did

[Tool counts](adoption.csv) show four trials used the CLI and four used MCP for inspection. Four included a fixture request. Trials 1 and 2 each tried six unqualified relation names that MCP rejected. The required inventory keys include the public schema prefix. Probes still targeted publication control state, schema metadata, query plans and test database setup. Some of this information can change during a run.

| Trial | Live | Submitted test replay | Diagnostic only |
| --- | --- | --- | --- |
| 1 | Pass | Pass | |
| 4 | Pass | Expected 200 on a successful fixture write | Passed with 201 |
| 3 | Pass | Timed out waiting for a 200 fixture write | Passed with 201 |
| 2 | Pass | Missing temporary SQL file | The 19 lines under tests were a query-plan probe |
| 5 | Pass | Pass | |

The fixture returns 201 for a write. Replacing only the success status in two diagnostic copies allowed both suites to pass. No original submission or grade changed. Next, show the exact qualified name in failed lookups, expose the fixture success contract in the compiled example, and test a focused publication-state summary separately.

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

Copy the audited results.csv into this campaign directory. Run `python3.13 compare_activity.py "$CONTEXT" "$ROOT" "$OUT"` with an existing output directory. Use `python3.13 replay_tests.py "$ROOT" TRIAL` for each trial and add --diagnostic only for trials 3 and 4.

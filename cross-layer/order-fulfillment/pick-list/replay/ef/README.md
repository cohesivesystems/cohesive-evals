# EF Core pick list

The [EF query](PickList.cs) runs on the conventional G0 application and its existing PostgreSQL views, tables and indexes. It uses Npgsql's EF provider 10.0.3, EF Core 10.0.4 and Npgsql 10.0.3. Candidate commit `ded2ec0` predates the timed workload.

| Responsibility | EF Core | Cohesive |
|---|---|---|
| Express eligibility | For each packed, unheld order, require a line and check that every SKU group's summed quantity fits its stock. The explicit line check excludes empty orders, which would otherwise satisfy LINQ's `All`. | Join eligible orders to lines, aggregate demand by order and SKU, then require every demand group to match sufficient stock. The inner join excludes empty orders. |
| Order and limit | `OrderByDescending`, `ThenBy` with explicit C collation, `Take(50)`. | Typed ordering and `Take(50)`. The PostgreSQL binding supplies collation and ordering guarantees. |
| Map once | One [DbContext](PickContext.cs) maps two views and the stock table. The line view can be keyless. | A reusable [PostgreSQL mapping](../linq/PickList.cs) declares identities, numeric and ordering guarantees. Two additional source views expose identity columns. |
| Serve a request | Inject the context, pass the location and cancellation token, materialize the projected rows with `ToListAsync`. | Prepare the relation at startup, bind the location, pass parameters to Npgsql, then read the typed response rows. |

Both approaches type-check the C# field references and parameterize the location. EF also materializes the projection directly. Cohesive makes the assumptions its compiler uses for ordering and aggregation explicit and keeps its relation separate from PostgreSQL placement. This task exercises one query and one provider. Cross-store portability and maintenance savings would require additional tasks.

EF translates grouped `All` to a correlated `NOT EXISTS` with a grouped `HAVING`. The [generated SQL](compiled.sql) also uses an indexed stock lookup per SKU. The frozen SQL expresses eligibility with `bool_and`. Plan capture wraps EF's own parameterized command in EXPLAIN outside the measured workload.

## Qualification

All 163 isolated checks passed at each scale. All six 600-second trials passed the frozen correctness and service-level checks. The independent audit recomputed the p99s from 115,200 foreground reads and 36,000 committed writes. All 24 actual plans (EF and frozen SQL, before and after shortage) used the queue index, visited 50 or 58 candidates respectively, and returned 50 rows without a blocking queue sort.

| Orders | Run | GET p99 ms | Visibility p99 ms | Final pages ms | DB CPU ms/write | App CPU ms/write | Buffer hits/write |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 1 | 7.15 | 5.46 | 43.87 | 9.17 | 8.33 | 1727.25 |
| 100,000 | 2 | 7.22 | 6.45 | 50.46 | 9.42 | 8.34 | 1726.66 |
| 100,000 | 3 | 7.18 | 5.71 | 39.27 | 9.39 | 8.18 | 1727.43 |
| 1,000,000 | 1 | 7.08 | 6.04 | 42.03 | 9.34 | 8.18 | 1726.15 |
| 1,000,000 | 2 | 7.20 | 5.67 | 46.07 | 9.58 | 8.14 | 1727.13 |
| 1,000,000 | 3 | 7.04 | 5.88 | 43.18 | 9.68 | 8.08 | 1727.29 |

EF and Cohesive were measured in separate sessions. Their timings describe each run on this workload. Only EF and frozen SQL plans were captured against the same snapshots in these six trials. [EF evidence](evidence/summary.json) · [Earlier Cohesive results](../linq/README.md)

## Reproduce

From the repository root, use the Python environment and Docker setup in the [pilot README](../../README.md). Use fresh output directories.

```sh
pilot=cross-layer/order-fulfillment/pick-list
python3.13 -B "$pilot/replay/ef/build.py" /tmp/pick-ef-build
export PYTHONPATH=.
py=/tmp/pick-venv/bin/python
"$py" -B "$pilot/replay/check_pages.py" /tmp/pick-ef-build /tmp/pick-ef-controls --arm ef
"$py" -B "$pilot/replay/qualify_replay.py" /tmp/pick-ef-build /tmp/pick-ef-runs --arm ef
"$py" -B "$pilot/replay/analyze.py" /tmp/pick-ef-runs --arm ef --require-ranked --audit-p99
```

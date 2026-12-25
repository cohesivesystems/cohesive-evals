# Add a cancellation counter to a populated order table

The original host stored a packed order with two units remaining, one released for shipping, and observation version 4. The new mapping adds `cancelled_units integer NOT NULL DEFAULT 0 CHECK (cancelled_units >= 0)`. This is an unscored SDK qualification on the archived database from the remainder pilot. [SDK issue](https://github.com/cohesivesystems/cohesive/issues/644) · [Published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f6f4af39)

## Deployment

The earlier SDK could create absent tables, validate types and nullability, and declare and validate a scalar check. It required a reviewed migration for a populated table and ignored native defaults. The new SDK adds an explicit integer default to that contract. The [application change](counter.patch) adds two declarations to the existing order mapping.

```csharp
.Default(domain.Orders, item => item.CancelledUnits, 0)
.Check(domain.Orders, item => item.CancelledUnits, SqlBinaryOperator.GreaterThanOrEqual, 0)
```

On an empty database, the new host's explicit `CreateIfMissing` bootstraps the mapping. On an existing deployment, drain old hosts first because their exact-column validation rejects the enlarged table. If the new mapping already validates, no DDL is needed. Otherwise confirm the old schema, apply the [reviewed upgrade](upgrade.sql), and require successful new-schema validation before serving. Stop for investigation if neither version matches. The advisory lock coordinates cooperating deployment tools and the ALTER takes a PostgreSQL table lock.

## Qualification

| Obligation | Observed |
|---|---|
| Fresh install | The new host created the table and persisted a new order with counter 0. |
| Existing order | Restored the hashed checkpoint without reseeding. The new column read 0. Every pre-existing field, including version 4, matched the original row. |
| Reapplication | Reapplied before and after cancellation. The nonzero counter stayed at 2. A duplicate cancellation after restart left stock at 9 and order/stock versions at 5/1. |
| Drift | The SDK and native SQL gates both rejected wrong type, nullable column, missing or incorrect default, and missing, weakened or unvalidated CHECK. The retry preserved the drifted catalog definitions. |
| Cancellation regression | Two serial schedules and three concurrent races passed 310 named observations. |

The [SDK probe](probe/Program.cs) uses the application's schema in a PostgreSQL read-only session. The [native SQL control](native-check.sql) independently checks the added column in the same database. Both run before and after the explicit migration retry on each drift fixture. This comparison covers admission of this column. The SDK additionally checks the mapped tables. [Qualification evidence](qualification.json) · [Retained observations](retained.json)

## Code size

For equivalent admission of the added counter, the mapped host adds **2 authored C# lines**. A standalone PostgreSQL gate uses **0 C# and 15 SQL lines**. Both in-place paths use the same **5 SQL lines** for deployment. Application C# goes from 869 to 871 and compiler-generated C# stays at 160. Counts use cloc 2.08, excluding the evaluator, packages and build scaffolding. These are implementation counts for this migration. [Measurement procedure](../../checkpoint/typed-host/README.md#reproduce)

## Reproduce

Start from the [typed cancellation workspace](../README.md#reproduce-the-replay) at SDK `287ed6fb`. From this directory set `work` to a disposable copy, `feed` to an empty directory and `out` to an existing results directory. Use absolute paths.

```sh
gh release download eval-sdk-f6f4af39 --repo cohesivesystems/cohesive --dir "$feed"
git -C "$work" apply --no-index "$PWD/counter.patch"
PYTHONPATH=../../driver python3.13 -c 'import sys; from pathlib import Path; from sdk_release import upgrade; upgrade(Path(sys.argv[1]), Path(sys.argv[2]), "287ed6fb", "06a05068c2cf55d84c31f32f9c1213b339768d3d7494ae9e8352e827948f0053")' "$work" "$feed"
python3.13 qualify.py "$work" "$out/qualification.json"
python3.13 ../grade.py "$work" ../evidence/cohesive "$out/retained.json" --sql upgrade.sql
```

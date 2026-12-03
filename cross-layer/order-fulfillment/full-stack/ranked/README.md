# Ranked picking on the cumulative order lifecycle

[Task #104](https://github.com/cohesivesystems/cohesive-evals/issues/104) · [Participant request](task.md) · [Page oracle](page_oracle.py) · [HTTP and SQL checks](qualify.py)

Each of the three participants starts with its own upgraded database from step 2. The same legacy order is cancelled with one unit shipped, two credited and nine available. The participants inherit the public warehouse writer tables. Their implementation strategy remains open.

The deterministic qualification fixture contains 120 added orders. It puts two Unicode identifiers at the 50th-place tie, reduces physical stock below a repeated SKU's combined demand, moves a ranked order across locations and grants a held order its allowance in two increments. The cancelled legacy order and its inventory credit must survive restart. The inherited conventional host fails the first complete-page comparison with HTTP 404.

Each author receives 45 minutes or 100,000 reported model tokens, whichever comes first, using the existing fresh-session driver. Retain the earlier PRs' qualification evidence separately from each new submission's behavior.

## Fresh authoring results

| Arm | Time | Total model tokens | Frozen submission |
|---|---:|---:|---|
| Conventional | 35.1 s | 117,063 | Passed all 15 ranked-page and continuity checks. SQL computes demand and coverage in one statement. C# sorts eligible rows with StringComparer.Ordinal before taking 50. |
| Cohesive | 24.0 s | 118,928 | No source change. The first page returned 404. |
| Cohesive + MCP | 16.5 s | 115,372 | Queried the semantic workspace. No source change. The first page returned 404. |

The controller stopped each author on the first reported token count at or above 100,000, including cached inputs. All three exhausted this limit long before 45 minutes. Conventional produced a working read endpoint but omitted participant tests and SUBMISSION.md. The two 404s tell us the authors did not implement the feature within this budget. The experiment did not measure a Cohesive query's correctness or speed.

After freezing, each submitted application passed the 310 retained cancellation observations and 3,452 offline lifecycle comparisons. These checks distinguish the native arms' missing new endpoint from a regression in the inherited behavior.

## Typed relation after the sessions

Both native repairs passed the same 15 checks on separate restored databases. The [relation](repairs/PickList.cs) sums each ticket to check completeness, joins it to the order, then sums by SKU and checks all required stock. The [PostgreSQL views](repairs/read-model.sql) adapt the writer tables and local partition to the typed source rows. The app uses the prepared reader to bind the location and return typed eligible entries. Both working solutions apply ordinal ordering and take 50 in C#.

The first prototype tried to sum per-SKU subtotals. PostgreSQL compilation rejected it because the original column's decimal-range evidence does not establish bounds for another sum after a join. The repair computes both totals from the original quantities. The SDK now also lets the app continue from the left row of a join without constructing a duplicate ticket record. [SDK PR](https://github.com/cohesivesystems/cohesive/pull/620) · [Published packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-e8c90c47)

Run `python3 repair.py FROZEN_WORK RELEASE_FEED OUTPUT` and `python3 qualify.py OUTPUT evidence/ARM REPORT --sql repairs/read-model.sql`. The reader budget allows the 120 assigned orders in this protocol. The next historical-load request must revisit that budget if the eligible population grows.

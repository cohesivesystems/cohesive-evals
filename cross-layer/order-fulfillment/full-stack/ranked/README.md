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

## PostgreSQL qualification on SDK 287ed6fb

The [typed relation](repairs/PickList.cs) groups lines twice. The order total checks that the ticket accounts for all remaining units. The per-SKU total makes two one-unit lines compete for the same stock. A left join preserves missing stock and grouped `All` requires coverage for every SKU. The [three storage views](repairs/read-model.sql) adapt the writer's tables and partition to the relation.

On the restored location A fixture, PostgreSQL returned 102 eligible rows to the reader. The executed command includes the location parameter, both sums, the left join, the stock check and a 121-row limit. The extra row detects overflow of the 120-row contract. C# sorts by descending priority and UTF-16 ordinal order ID, then returns the first 50. At exactly 120 eligible rows the page matched the oracle. At 121 the reader raised an error and the host returned HTTP 500. [Executed SQL, plan and boundary check](audit/evidence/typed-query.json)

Moving `OrderByDescending(Priority).ThenBy(OrderId).Take(50)` into the relation compiled in C#. SDK registration then returned `REL2255` because it lacked proof of ordinal ordering over the ID domain. The fixture deliberately ties U+10000 and U+E000 at the cutoff. UTF-16 ordinal puts U+10000 first, while PostgreSQL's UTF-8 C collation puts U+E000 first. The ASCII ordering guarantee used by the earlier pick-list pilot would exclude valid IDs here. [Ordered-query control](audit/ordered-query.patch) · [Registration diagnostic](audit/evidence/ordered-control.json)

| Ranked implementation | Application C# added | Total application C# | Source-generator C# |
|---|---:|---:|---:|
| Conventional Npgsql | 34 | 653 | 1 |
| Cohesive with the rehearsal's SQL view | 74 | 943 | 160 |
| Cohesive with the typed relation | 58 | 927 | 160 |

All three passed the same 15 page and continuity checks and all 310 retained cancellation observations. Counts use cloc 2.08 on the application before and after adding ranked picking. This includes SQL embedded in C# strings. The typed implementation also has nine lines of separately authored SQL in its storage views. These are maintainer replays on the same cancellation implementations. [Build and grade evidence](audit/evidence/comparison.json)

### Reproduce the qualification

Start from the [typed and conventional cancellation workspaces](../remainder/README.md#reproduce-the-replay) on the pinned SDK. Use disposable copies for each build.

- **Conventional** — apply [the conventional ranked submission](evidence/conventional/session/submission.patch).
- **Handwritten SQL** — on a typed cancellation copy, apply the `src/` hunks of the [budget-02 ranked submission](../driver/evidence/budget-02/ranked/cohesive/submission.patch).
- **Typed relation** — on another typed cancellation copy, copy [PickList.cs](repairs/PickList.cs) into `src/Fulfillment.Application` and add `app.MapPickList();` after `HostSetup.Configure(app);` in Program.cs.
- **Ordering control** — copy the typed ranked workspace and apply [ordered-query.patch](audit/ordered-query.patch) at its root.

From the repository root, set the four workspace paths and an existing output directory, then run:

```sh
p=cross-layer/order-fulfillment/full-stack
export PYTHONPATH="$PWD:$PWD/$p/driver"
cd "$p/ranked"
python3.13 qualify.py "$conventional" evidence/conventional "$out/conventional.json"
python3.13 qualify.py "$manual" evidence/cohesive "$out/manual.json"
python3.13 audit_query.py "$typed" "$out/typed-query.json"
python3.13 audit_query.py "$control" "$out/ordered-control.json" --ordered-control
```

# Alchemy through search cutover

Both TypeScript configurations qualified for historical import and Elasticsearch publication in [#340](https://github.com/cohesivesystems/cohesive-evals/issues/340). Each started from its own cold-restored [ranked handoff](../alchemy-qualification-338/README.md). Each search run restored the corresponding successful import dump. Dispatch remains on its own branch.

These are fixed references. Raw SQL retains the archived order commands. Native retains the Alchemy Domain lifecycle. Each gets the same [import worker](../../tasks/historical/alchemy/history.ts) and [publication worker](../../tasks/search-cutover/alchemy/publication.ts) because the warehouse writes directly to common PostgreSQL tables. Each uses its own ranked query, application tree, lockfile and frozen Node image. No dependency changes were required. The exercise leaves open how an author would choose to use Domain for new work. No author sessions ran.

## Observations

| Check | Raw SQL | Native Domain |
| --- | ---: | ---: |
| Imported after pause, restart and resume | 1,024 | 1,024 |
| Tickets completed in the 16 then 4 rows/s windows | 95, 24 | 97, 25 |
| Assignments / lines / exact matches during forced commit failure | 0 / 0 / 0 | 0 / 0 / 0 |
| Same counts after recovery | 1,024 each | 1,024 each |
| Stock update visible | 256 ms | 226 ms |
| Assignment move visible on both pages | 342 ms | 357 ms |
| External reads with PostgreSQL paused | 4 | 4 |
| Production / test LOC after import | 538 / 408 | 602 / 76 |
| Production / test LOC after cutover | 652 / 408 | 716 / 76 |

Timings are individual observations under local load. LOC counts nonblank source lines including comments and SQL using the transfer convention. Tests are inherited. [Results](results.json) pin the task packets, all staged files, images, input and output dumps, search snapshots, rate windows, fault observations and controls. The baseline input hash identifies the expanded HTTP seed including invariant and lifecycle cases. The earlier campaign's seed field identifies the transfer seed.

- The worker locks the progress row and commits the assignment, line and cursor together. The broken variant skips line insertion. Both graders caught missing lines and matches at `atomic-progress`.
- With search writes blocked, publication was accepted and picker reads continued. After activation and restart the application read Elasticsearch directly, including an independently written diagnostic document during a PostgreSQL pause. Both truncated variants returned the first 10 rows at A and failed `picker-A`.
- Each single-host publisher uses transactional dirty locations and whole-document replacement. A forced local commit failure after an acknowledged PUT retained the claim. Replay advanced B's version from 1 through 2 to 3 with the same logical replacement and no outstanding claim. This injection targets the reference's dirty table. Other designs need a corresponding fault seam. The normal cutover grader observes HTTP and storage independently.
- Cold restoration of both stores preserved pages and versions A=2, B=3, H=1. Both stages checked the inherited cancelled balance and widget stock on their carried database. The search grader also checked completed import progress.

## Preservation scope

The [v1 graph](../../graph-v1.json) has 17 cumulative check IDs at import and 20 at cutover. The following suites exercised those surfaces on the unchanged later sources. Earlier tasks used separate restores of their own inputs so operations such as cancelling the original order could run again. This evidence does not assign a cumulative pilot score or measure attrition under [#327](https://github.com/cohesivesystems/cohesive-evals/issues/327).

| Suite | Coverage |
| --- | --- |
| Baseline | Inventory identity and conservation, lifecycle commands and restart. 52 HTTP observations, 180 invariant commands, 20 packing checks, 450 steps across 130 paths and three upgrade profiles with restart. |
| Partial release | Upgrade, grant, consumption and revocation across 33 checks. |
| Remainder | Balance, single credit and ship race across five schedules. |
| Ranked | Eligibility, ordering and refresh across 15 checks. |
| Historical | Atomic tickets, pause and resume, rate and freshness. Repeated on cutover source, including a fresh commit abort. |
| Search | Backfill, live cutover and disconnected reads. |

An initial raw SQL test setup lacked PostgreSQL. The harness now restores a separate database for inherited npm tests. Earlier order-only replays also exposed an idle worker querying an absent archive. Both final sources check for warehouse provisioning at startup. All references, controls, faults and replays were rerun after that fix.

## Reproduce

Run the [previous replay](../alchemy-qualification-338/README.md#replay) first, retaining its shell variables and output. Also have the [pinned Elasticsearch image](../../tasks/driver/warehouse_search.py) locally. Run from repository root using fresh outputs. The baseline uses host Node and only accepts the reviewed source manifests. The other checks use the offline Node images. The driver runs migrations twice. Task packets differ from the originals only in search client setup guidance.

```sh
set -e
d="$t/driver"
for arm in alchemy alchemy-native; do
  parent="$out/history-$arm"
  for task in historical search-cutover; do
    base="$out/$arm-$task"
    for mode in reference fault broken; do
      python3.13 "$d/qualify_warehouse.py" "$task" "$arm" "$parent" "$base-$mode" --mode "$mode"
    done
    parent="$base-reference"
    python3.13 "$d/recheck_warehouse.py" "$parent" "$out" "$out/history-$arm" "$base-regression"
    npm_config_offline=true python3.13 "$b/verification/typescript.py" "$base-baseline" --condition "$arm" --reference "$parent"
  done
done
```

Only the specified defect satisfies a broken run. Setup, build, migration and test failures cannot qualify a control. Compare archive hashes along each replay's own chain because fresh dumps and search snapshots can have different bytes.

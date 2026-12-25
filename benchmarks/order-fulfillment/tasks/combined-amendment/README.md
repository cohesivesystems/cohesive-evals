# C1 · Preserve a warehouse assignment during a mixed amendment

[Product request](task.md) · [I8 admission checks](parent.py) · [C1 checks](c1_checks.py) · [Results](results.json)

The [combined path](../../sequences/HISTORY-AND-INTEGRATIONS.md#combined-follow-up)
starts with two partner orders sharing the external number `ext-17`. Only
partner B sends the warehouse changes. Both orders already have local
stock reservations. Neither has been submitted to an external provider.

## One database lineage per reference

The contract, both sets of assertions, the gated feed and the schedule
tests were frozen together at `4cbaadc48`, before any C1 patch or the
Alchemy ingestion bridge was written. All three applications used the
same HTTP and upstream trace checks. No agent sessions were run.

* Conventional C# and Cohesive start from their own [I8](../partner-coverage/README.md)
  application, idle archive and order identities. The SDK stays at
  `0.1.0-eval.9c40c031`. The later webhook SDK is outside this lineage.
* Alchemy had no I8 parent. [The ingestion bridge](alchemy/ingestion.patch)
  extends the native remainder source and database from transfer-03.
  It provisions seven units of a new SKU, accepts and retries two partner
  submissions, then polls the original two sources through five carton
  pages. The order IDs come from HTTP receipts. No order or checkpoint
  is copied from C# or from a reservation or webhook application.
* All three hosts start at the same observed feed positions. The
  [parent gate](parent.py) holds the first source, advances the second,
  applies a real operator date change between revisions 4 and 5, closes
  the two gaps, replays a bad copy and resumes the first source. It compares
  both coverage reports at every boundary, checks both order balances,
  verifies the date decision and checks source traces.
* Stop the parent and save its database and application hashes. Apply
  one patch to that exact application, restore its own dump under fresh
  credentials and run the C1 schedule. Restart the upgraded application
  against the same database after the second edit. Save the final source,
  order keys and dump for the next evolution. The second run starts
  again from each original input, independently of the first run.

## Observed behavior

| Carton revision | Change | Warehouse and actor | Other observations |
|---|---|---|---|
| 5 | Upgrade | east, unprotected | The earlier date conflict is still readable |
| 6 | Partner requests west | west, unprotected | No warehouse conflict |
| 6 | Operator B assigns central | central, operator-b | Actor hints in the body are ignored |
| 7 | Partner requests east and a new date | central, operator-b | Keep both overrides, change the note to North door and free one stock unit |
| 7 | Operator A assigns west, then restart | west, operator-a | The original decision still says central and operator-b |
| 7 then 6 | Duplicate and stale update | west, operator-a | Still ten distinct carton positions |
| 8 | Warehouse omitted | west, operator-a | Note changes to Ramp |
| 9 | Matching request | west, operator-a | No new conflict, all twelve positions covered |

The other partner stays at revision 2 with two units. The grader checks
401, 403, 404 and 400 cases separately. All three references passed
the parent and C1 checks twice from independent restores. The [negative controls](controls) each failed
on the intended public observation.

| Reference | Where the decision is made | Planted fault | First failing check |
|---|---|---|---|
| [Conventional](conventional/amendment.patch) | Lock current terms and append a conflict in the existing PostgreSQL batch | Overwrite the protected warehouse | `assignment/2` |
| [Cohesive](cohesive/amendment.patch) | The atomic acceptance Process records both skipped fields, then advances the typed intake entity | Read the current actor for a past decision | `blocked/2` |
| [Alchemy](alchemy/amendment.patch) | The Intake aggregate evolves assignments and conflicts from accepted events | Suppress the note when warehouse assignment is blocked | `delivery` |

A first Cohesive prototype used two decision entities with identical
observation shapes. Binding failed because the SDK could not select a
unique repository. The working reference uses one skipped-field type
and distinguishes warehouse decisions by a key prefix. The legacy
entity ID, table, transition ID and date keys remain stable. The app
still supplies the cursor migration fingerprints for the new page and
command contracts, and writes endpoint and authorization bindings.

The Alchemy bridge covers the required two-source slice. It has no full
I1–I8 regression grade. Its aggregate commit and local stock projection
are separate writes with cursor advancement after projection. The checks
use settled boundaries. They establish neither cross-store crash atomicity
nor the behavior of simultaneous operator edits. C1 makes no claims
about external reservation, customer notification, or relative performance.

## Reproduction

Run from this directory with Python 3.11, Docker and the existing offline
images. Use the two output directories from [I8](../partner-coverage/README.md#reproduce)
and a native remainder checkpoint from [native_parent.py](../webhook-publication/native_parent.py).
Use the image digest recorded in [results.json](results.json). Use fresh paths.
The source and image are pinned. Database dumps and generated IDs from
a fresh chain have their own hashes.

```sh
python3.11 -m unittest discover -s .
python3.11 qualify_c1.py conventional "$i8_conventional" "$out/conventional"
python3.11 qualify_c1.py cohesive "$i8_cohesive" "$out/cohesive"
python3.11 qualify_c1.py alchemy "$native_remainder" "$out/alchemy"
for arm in conventional cohesive alchemy; do
    python3.11 qualify_c1.py grade "$out/$arm" "$out/$arm-final"
done
```

Run each control on its own restore. A nonzero exit only counts when
`result.json` reports `behavioral` with the expected assertion and value.
Build, setup, missing fixture and failed parent checks are separate failures.

```sh
python3.11 qualify_c1.py grade "$out/conventional" "$out/overwrite" --control overwrite
python3.11 qualify_c1.py grade "$out/cohesive" "$out/actor" --control actor
python3.11 qualify_c1.py grade "$out/alchemy" "$out/note" --control note
```

## Following the continuous path

Continue from C1 through [C2 assignment review](preview/README.md),
[C3 impact](impact/README.md), [C4 notification](impact/delivery/README.md)
and [C5 reservation transfer](impact/delivery/transfer/README.md).
Each SDK replay retains its predecessor. The [C5 binding comparison](impact/delivery/transfer/bindings/README.md)
contains the last Cohesive application overlay and interrupted upgrade checks.

Run the offline evidence and control tests from this directory with Python 3.11.

```sh
find . -name 'test_*.py' -exec dirname {} \; | sort -u | while read -r directory
do
    (cd "$directory" && python3.11 -m unittest discover) || exit 1
done
```

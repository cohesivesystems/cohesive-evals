# Location-specific SKU quarantine

Start both .NET conditions at merged #77 (`6132390`). On the existing GET, exclude the entire order when any demanded SKU is quarantined at its location. Clearing quarantine restores eligibility subject to the existing rules. Preserve the quantity, ordering, 50-row limit and result shape. Quarantine is a committed stock fact. This evolution adds no public write endpoint.

Use the original 100,000- and 1,000,000-order snapshots. Freeze the expected complete ordered pages before changing the two candidates. Exercise quarantine, refill, simultaneous quarantine at two locations, independent clearance, and clearance while stock is insufficient. Include an eligible mixed-SKU order and duplicate lines. Capture the real HTTP query plan before quarantine, while eight high-priority orders are excluded, and after release. Require 50, 58 and 50 candidates from the priority index respectively and no blocking order sort.

Keep the original query, SDK and EF pins, SQL baseline and oracle available. Compare edits to schema, source mapping, query, response type and endpoint. Use independent candidate commits and the same frozen acceptance criteria. This is a code-maintenance pilot with a shared author and sequential work. Authoring speed and throughput are outside this comparison.

## Results

The independent [expected pages](golden.json) were committed at `09334b4`. Both conditions passed all 48 quarantine page observations per scale. All 163 earlier page observations also matched the #77 evidence at each scale for each condition. Across the 12 actual HTTP plans, PostgreSQL used `pick_queue` and visited 50 candidates initially, 58 with the shared SKU quarantined, and 50 after release. [Plans and observed hashes](evidence/)

| Application change | EF Core | Cohesive |
|---|---|---|
| Persist quarantine | Shared stock-table migration, default false | Same migration |
| Expose the fact | Add the column to the mapped stock record | Add the field to the stock record and expose it through the existing stock view |
| Express eligibility | Add `!s.Quarantined` to the correlated stock lookup | Add `!s.Quarantined` to the stock coverage join |
| Demand calculation, response DTO and endpoint | Unchanged | Unchanged |

For this rule, both implementations localized the behavior to stock coverage. Cohesive's named demand calculation stayed intact, as did EF's grouped sum. The existing Cohesive storage view added one projection edit. [EF changes](ef.patch) · [Cohesive changes](cohesive.patch) · [Shared migration](stock.sql)

## Reproduce

Use the #77 [toolchain and requirements](../README.md) and fresh output directories. From the repository root:

```sh
p=cross-layer/order-fulfillment/pick-list
python3.13 -B "$p/build.py" /tmp/quarantine-g0
python3.13 -B "$p/replay/ef/build.py" /tmp/quarantine-build --quarantine
python3.13 -B "$p/replay/build.py" /tmp/quarantine-g0 /tmp/quarantine-build --linq --quarantine
export PYTHONPATH=.
py=/tmp/pick-venv/bin/python
"$py" -B "$p/quarantine/verify.py" /tmp/quarantine-build /tmp/quarantine-observations
for arm in ef cohesive; do
    "$py" -B "$p/replay/check_pages.py" /tmp/quarantine-build "/tmp/quarantine-retained-$arm" --arm "$arm"
done
```

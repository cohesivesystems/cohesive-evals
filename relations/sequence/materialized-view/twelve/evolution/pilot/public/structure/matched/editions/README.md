# Stage 18 · Issued manifest editions

Two loads can reference different editions of one dispatch label. An issued
name survives edits to the live label. Correcting a historical row can change
both keys, requiring refresh of the old and new owners exactly once.
See the [requirement](requirement.md) and [matched design](protocol.md).

## Qualification

Both [reference implementations](references.py) passed all 58 checks and
fresh-process readback. All eight unchanged starters passed the 51 inherited
checks and failed the first edition check. All four [partial solutions](faults.json)
failed at the intended checks. The [manifest](manifest.json) identifies the
16 local assignments. These controls measure the scorer and reference code.

| Check | Behavior |
|---|---|
| EV-18-1 | Two editions, repeated stops, empty overrides, unrelated history and independent Load Search |
| EV-18-2 | Multi-page correction and deletion of a masked live label |
| EV-18-3 | First archive arrival, hidden-stop exclusion and fallback after deletion |
| EV-18-4 | Old and new owners across a label move and a two-key correction |
| EV-18-5 | Reissue and removal of stale ownership |
| EV-18-6 | Stop transfer with retargeting, later corrections and rebuild |
| EV-18-7 | Clearing the edition, live fallback and subsequent archive deletion |

The first conventional reference passes editions into the visit reader,
batches exact pairs and pages the union of before and after owners. Its diff
adds 29 lines and removes 10 across 13 regions. Cohesive adds six and removes
one across three regions. It binds the table, declares the pair and gives
its name precedence. The SDK derives incremental maintenance. These counts
describe the two reference edits only.

```csharp
var issued = loads.Optional<LabelEdition>()
    .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
    .On(stops, s => s.DispatchLabelId, e => e.LabelId)
    .For(stops, s => s.Id);
```

## Local reproduction

Use the stage 16 Python paths plus labels, repair, repair/capacity and editions.
FEED is the corrected stage 17 feed. PREVIOUS contains stage 16 packets.
Use a new RUN directory.

```sh
python3.13 check_editions.py
python3.13 editions.py references "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 editions.py controls "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 edition_faults.py "$FEED" "$MATRIX" "$RUN"
cmp "$RUN/faults.json" faults.json
python3.13 edition_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 edition_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

For authorized sessions use the validate arguments with live, grade and
export in order. Build the existing quality profiler before export.

# Native effective-dated dispatch names

Both references passed all 65 stage 19 checks and cold reopen. All eight
unchanged stage 18 starters failed at EV-19-1 after passing 58 checks.
The [qualification receipts](qualification.json) identify the frozen
scorer, database images, applications and replacement SDK files.

| Reference | Physical lines | Nonblank lines |
|---|---:|---:|
| Conventional C# (unchanged) | 533 | 500 |
| Cohesive on 0447e4c8 | 194 | 177 |
| [Cohesive on 80ee8a5a](Cohesive.cs) | 135 | 122 |

Counts cover the full reference files, including the contract adapters.
This is a reference qualification. The [original authoring study](../README.md)
remains pinned to 0447e4c8. No new model sessions or performance measurements
were run.

## What changed

Both views include FacilityDetails on their own filtered stops. The scoped
alias and edition lookups infer the child identity. Route Search declares
DispatchName with On and AsOf and keeps the previous fallback order.
The [SDK](https://github.com/cohesivesystems/cohesive/commit/80ee8a5ab4aa62437b3a6f1ebec101963ce38f20)
now resolves page winners and refreshes the union of the before and after
intervals through the ordinary ApplyAsync path. The application no longer
defines a winner view, issues reverse SQL or manages a correction transaction.

All five seeded defects reached the expected assertion. Conventional
exclusive starts, missing interval ends and after-only invalidation failed
at EV-19-1, EV-19-2 and EV-19-3 respectively. Cohesive ignored deletes
failed at EV-19-4 and prioritizing the issued edition failed at EV-19-1.
The end-boundary mutation moved to conventional C# because only that
application still implements the interval SQL.

## Reproduction

Use the [stage 19 environment](../README.md#local-reproduction) and copy
its FEED to a fresh NATIVE_FEED. Build the pinned PostgreSQL adapter in
Release for net10.0. Copy Cohesive.Relations and Cohesive.Adapters.Postgres
DLL and XML files from its output to NATIVE_FEED/Cohesive/feed/lib.
Run from this directory with an empty RUN. The verify action checks the
saved grades without launching containers.

```sh
python3.13 qualify_native.py all "$MATCHED" "$NATIVE_FEED" "$MATRIX" "$RUN"
python3.13 qualify_native.py verify "$MATCHED" "$NATIVE_FEED" "$MATRIX" "$RUN"
cmp qualification.json "$RUN/qualification.json"
```

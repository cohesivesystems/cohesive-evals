# Passing relationship keys from the current page

The [component study](../swaps/README.md) found that all eight stage 12 authors given the reviewed reader rewrote how visit and equipment helpers got their keys. This comparison changes that part of the starter while keeping the helper methods and document projection.

The reviewed reader already knows the matched customer ID for a load. The modified reader passes that value, including null for a missing customer, through ReadVisits into Visits. It adds equipment_id to the existing load query and passes the non-null primary equipment IDs into Units. This lets the helpers read stops and assignments directly. The assignment query retains the 100-row cap and one overflow probe. The union of primary and assigned equipment keys, alias lookup, stop ordering and projection stay intact.

## Local qualification

Each of the 24 distinct starters passed the preceding stage's checks and fresh-process readback. Stage 12 starts from stage 11 (28 checks), and stage 14 from stage 13 (34 checks). The [generator](page_keys.py) verifies the hashes of both baseline sources and checks byte equality from the document projection through storage for each modified reader.

A separate [completed-reference check](target_check.py) applies the same edits to the reviewed solutions for the actual tasks. RouteSearch passes its own matched customer IDs without consulting the main document. The [results](target.json) cover all 31 cancelled-stop checks and 38 route-summary checks with readback. These are functional checks. They cannot measure model authoring cost.

## Matched comparison

The [schedule](manifest.json) groups three readers within each stage, repeat and choice of owner and publication code. GPT and reviewed use the exact corresponding sources from the previous study. Keys changes only the reviewed reader. Stage 10 predates the equipment assignment helpers. Each trial includes all four combinations of GPT and reviewed owner and publication code. The second trial reverses the reader order within each triple.

Compare the two reviewed variants first, then measure the residual difference between the page-key version and GPT within the same triple. Report the stage totals, both repeats, correctness and changed lines alongside charged tokens. Retain failed attempts in the main comparison. Treat first-update cache sensitivity and fully passing triples separately. With two repeats per setting this is exploratory and does not establish statistical equivalence.

## Reproduction

Use the public-plan qualification output as MATRIX and an unused directory as OUTPUT. From the repository root, regenerate the controls without model calls.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study:$study/infrastructure:$study/swaps"
python3.13 "$study/page-keys/page_keys.py" "$MATRIX" "$OUTPUT"
```

For completed-reference checks use the [staged pilot driver](../../README.md) with the same additional module paths, and run target_check.py with the locked packet directory, qualification matrix and a new output directory. Keep those outputs separate from author submissions.

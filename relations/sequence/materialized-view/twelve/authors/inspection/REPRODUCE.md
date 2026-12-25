# Reproducing the paired inspection screen

## Offline verification

Follow [the blind study prerequisites](../blind/README.md#reproduction) for the archived controller, `CAL/new-parent/lib`, `CAL/new-candidate/lib` and their Relations substitution. This subset needs only the .NET workspaces. No Node modules, live models or database services are needed for the evidence tests. Set `R` to the scratch root containing the historical `driver`. Run from the repository root.

```sh
base="$PWD/relations/sequence/materialized-view"
export PYTHONPATH="$PWD:$R/driver:$base/pilot:$base/twelve:$base/twelve/authors"
cd "$base/twelve/authors"
python3.13 -m unittest test_inspection
```

The first test checks all [pages](pages) against [#330](https://github.com/cohesivesystems/cohesive-evals/pull/330). To regenerate the exact CLI responses, follow [the qualification](../../../../../../cross-layer/order-fulfillment/full-stack/dual-approval/adoption/explain/README.md#reproduce) in its own environment and add `--pages "$scratch/pages"` to the qualification command. Compare with `diff -r`. Each page filename is an offset for one frozen input. The reader sees only their own pages at `/inspection`. The export uses the same C# relation declaration with temporary assembly visibility. The offline application build and database replay still use the original v3 or v4 libraries.

The second test checks the committed submissions, token accounting, diagnoses and declared assertions against the [original observations](../blind/results.json). It does not rebuild the submissions. For an independent database replay, use `blind_replay.replay` with each record's `arm`, frozen `filename`, a new output path, `R` and `CAL`. The controller logs remain private.

## Fresh sessions

In a separate checkout, point `BIN` at the original Linux ARM64 exec server with the SHA-256 recorded in the GPT rows. Use absolute paths. Run `validate` before committing to paid sessions. The `launch` step uses the authenticated Codex controller for twelve independent turns. The `grade` step uses isolated PostgreSQL and MongoDB instances. It can run again to pick up later submissions. Collection replaces the checkout's comparison artifacts, so use a disposable copy.

```sh
X=$(mktemp -d)
python3.13 inspection_run.py validate "$X" "$R" "$CAL" "$BIN"
python3.13 inspection_run.py launch "$X" "$R" "$CAL" "$BIN"
python3.13 inspection_run.py grade "$X" "$R" "$CAL" "$BIN"
python3.13 inspection_run.py collect "$X" "$R" "$CAL" "$BIN"
python3.13 -m unittest test_inspection
```

Each author gets the same [task](../blind/task.md) with Search.cs substituted for FILE. Source, normal SDK libraries, XML and build inputs remain available in both conditions. Only the treatment adds the qualified JSON and instructions for finding the other two pages. Each grade reconstructs the trusted project from the submitted Search.cs alone. The scorer reads answer.json separately. Missing or malformed answers cannot earn an exact diagnosis. A build or infrastructure failure has no behavioral verdict.

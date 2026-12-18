# Reproduce the export trial

Use the [#353 setup](../check-discovery/REPRODUCE.md) to obtain the verified #353 starter and matching CLI in `$V`. Use the same private archive, previous application, pinned local Docker images, Python 3.13, Python path and controller binary. Keep the #353 root intact. Only the authoring step requires credentials.

## Offline controls and live qualification

Reconstruct the four #353 trees under `$V/candidates` using its public patches if necessary. The replay checks each input hash. Run the following from the repository root.

```sh
Z=$(mktemp -d)
X="$Z/run"
args=("$X" "$V" "$DB" "$SRC" "$BIN")
python3.13 "$Q/export_trial.py" stage "${args[@]}"
python3.13 "$Q/qualify_export.py" "$V" "$Z/probes"
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$X" "$BASE" "$FEED" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_pause
python3.13 -m unittest discover -s "$Q"
```

Run `dotnet restore src/Fulfillment.Application --locked-mode` then `cohesive check --project src/Fulfillment.Application/Fulfillment.Application.csproj` in a disposable starter copy with the matching CLI. Compare the emitted partner and payment entries to [controls.json](controls.json). The offline controls apply [starter.patch](starter.patch) to disposable copies of #353, plus the named edits from [controls](controls) only where indicated. Build failure precedes execution. A failed validation must leave the previous snapshot unchanged.

## Regrade without authoring

Use the [archived reconstruction loop](../fresh/REPRODUCE.md#regrade-without-a-model) with `root` set to the new `X` and `study` set to `Path(os.environ["Q"]) / "export-preflight"`. Export `X` and `Q` first. Verify each tree before grading. Use a separate results folder.

```sh
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$P/verify_pause.py" "$X/archived/$slot" "$DB" "$SRC" "$X/regraded/$slot" || exit 1
done
```

## New authoring only

Preserve existing evidence. Use a new evidence directory on a separate branch with the same protocol, treatment and controls. Run the preparation above with a new scratch directory. Review all gate results before committing a fresh assignment. The permitted order of concurrent operations may differ. Only `start` requests paid sessions.

```sh
python3.13 "$Q/export_trial.py" pin "${args[@]}"
# Commit the assignment before dispatch.
python3.13 "$Q/export_trial.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/export_trial.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/export_trial.py" report "${args[@]}"
```

Review the actual command, output and following edits for each reported signal. Keep the raw traces private. Never infer successful export from a shell exit code alone.

## Check the final trees offline

For each reconstructed submission, copy its full tree to a fresh working directory in the pinned image. From the root of that copy, run `dotnet run --project Development -- "$PWD"` with no configured connection. Compare the exit, service results or earlier registration error with `frozenExport` in [export-evidence.json](export-evidence.json). A successful run can overwrite the snapshot, so discard the copy. Never run export in the frozen or graded trees. The `author` entries came from contemporaneous command output and cannot be reconstructed from a final tree.

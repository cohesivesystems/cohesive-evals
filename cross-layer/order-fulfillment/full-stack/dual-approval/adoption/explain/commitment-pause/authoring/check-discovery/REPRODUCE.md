# Reproduce the check discovery trial

Use the [#352 prerequisites](../fresh/REPRODUCE.md) and paths from the eval root, including Python 3.13 and the private checkpoint, Docker images and executable. Keep the earlier `N` and `U` folders read-only. `N` contains the #350 starter and reconstructed submissions. `U` contains the verified #352 starter. Reporting command signals for both campaigns additionally requires the hash-matched private traces in `$U/frozen`. No author credentials are needed for grading.

## Preparation

```sh
work=$(mktemp -d)
V="$work/run"
FEED="$work/feed"
args=("$V" "$U" "$DB" "$SRC" "$BIN")
gh release download eval-commitment-6004aac1 -R cohesivesystems/cohesive -D "$FEED"
python3.13 "$Q/discover_check.py" stage "${args[@]}" --original "$N" --feed "$FEED"
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$V" "$BASE" "$FEED" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_pause
python3.13 -m unittest discover -s "$Q"
```

## Regrade without authoring

Use the [#352 reconstruction loop](../fresh/REPRODUCE.md#regrade-without-a-model) with `root` set to the new `V` and `study` set to `Path(os.environ["Q"]) / "check-discovery"`. Export `V` and `Q` first. Verify the tree hashes before grading. Keep these results separate from the first grades.

```sh
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$P/verify_pause.py" "$V/archived/$slot" "$DB" "$SRC" "$V/regraded/$slot" || exit 1
done
```

## New authoring trial only

Preserve this assignment and results. Work on a separate copy with a new evidence directory and a clean run folder. Pin and commit the assignment before launching. Concurrent controls can observe a different permitted commit order. Only `start` launches model calls. No automatic retries. Keep raw transcripts private and manually verify each command lead before interpreting tool use.

```sh
python3.13 "$Q/discover_check.py" pin "${args[@]}"
# Commit the assignment and protocol before continuing.
python3.13 "$Q/discover_check.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/discover_check.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/discover_check.py" report "${args[@]}"
```

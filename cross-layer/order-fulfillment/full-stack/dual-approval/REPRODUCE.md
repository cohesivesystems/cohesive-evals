# Reproduce the approval continuation

Follow the [membership setup](../warehouse-membership/REPRODUCE.md) through rebuild and stage. Keep that directory as `$previous` and retain its Python environment. No previous author session or scratch database is needed. The approval input uses the public patch and verifies the reconstructed source tree separately for each arm.

```sh
u="$f/dual-approval"
v="$f/warehouse-membership"
export PYTHONPATH="$PYTHONPATH:$PWD/$v"
root=$(mktemp -d)/approval
python3.13 "$u/prepare.py" "$previous" "$root"
for arm in conventional cohesive cohesive-mcp; do
  python3.13 "$v/submission.py" "$root" "$arm" --replay \
    --sources "$u/pins/sources.json" --evidence "$u/results/$arm"
  option=
  if [ "$arm" = conventional ]; then option=--conventional; fi
  python3.13 "$u/verify_approval.py" "$root/submitted/$arm" \
    "$root/stage/evidence/$arm" "$root/grades/$arm" $option
done
```

A nonzero grade leaves each result under the output directory. For a single scenario supply an output JSON filename followed by its name and the same arm option. A missing lock observation is inconclusive. A build error supplies no behavioral evidence. Each scenario restores the inherited database, runs the existing migration, and uses private provider ledgers and fresh credentials. A live fixture failure should be investigated separately from the submission.

For another author cohort, stop after prepare. Seal all arms using the [same dispatcher](../warehouse-membership/dispatch.py) with `--seal` and review the new input and dispatch hashes before authoring. Dump bytes can differ on a fresh PostgreSQL restore. Run one dispatch per arm without that flag. Once each controller has stopped, use `submission.py "$root" "$arm" --sources "$u/pins/sources.json"` to freeze and reconstruct. Only use `--source-only` after a documented service snapshot failure. Publish reviewed deltas to new evidence directories with `--export-source --evidence`. Preserve the original observations.

## Author tests

Run separately from grading, on the reconstructed applications. The conventional focused test includes live partner recovery. Both native arms have an offline executable and inherited live membership tests. The CLI submission also provides a separate approval integration test.

```sh
python3.13 "$v/author_tests.py" "$root" conventional
for arm in cohesive cohesive-mcp; do
  python3.13 "$v/author_tests.py" "$root" "$arm" --suite offline
  python3.13 "$v/author_tests.py" "$root" "$arm"
done
python3.13 "$v/author_tests.py" "$root" cohesive --suite supervised
```

## Negative controls

In a separate copy, remove the proposer's grant check and the application and database self-approval checks. The two runs must exit nonzero with the exact named [failures](controls/results.json). A build problem or an unrelated error does not qualify.

```sh
cp -R "$root/submitted/conventional" "$root/control"
git -C "$root/control" apply --no-index "$PWD/$u/controls/unchecked-proposer.patch"
for scenario in authority proposer_removed; do
  python3.13 "$u/verify_approval.py" "$root/control" "$root/stage/evidence/conventional" \
    "$root/control-$scenario.json" "$scenario" --conventional || cat "$root/control-$scenario.json"
done
```

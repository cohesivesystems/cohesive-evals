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

## Post-session SDK replay

Use the frozen `$root` from above. The [development SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-participant-grants-c5b1280a) includes the package and tool hashes. The replay checks those hashes against [the pins](replay/sdk.json), upgrades both projects in each copy, and verifies the resulting trees. It uses the same pre-approval database snapshots. It does not migrate existing approval records from the two experimental schemas.

```sh
scratch=$(mktemp -d)
gh release download eval-participant-grants-c5b1280a -R cohesivesystems/cohesive -D "$scratch/feed"
copy="$scratch/replay"
python3.13 "$u/replay_approval.py" "$root" "$scratch/feed" "$copy"
for arm in cohesive cohesive-mcp; do
  python3.13 "$u/verify_approval.py" "$copy/submitted/$arm" \
    "$copy/stage/evidence/$arm" "$copy/grades/$arm"
  python3.13 "$v/author_tests.py" "$copy" "$arm" --suite offline
  python3.13 "$v/author_tests.py" "$copy" "$arm"
done
python3.13 "$v/author_tests.py" "$copy" cohesive --suite supervised
```

For the negative control, remove only the participant grant on a third copy. Expect a named behavioral failure at `approval.already-removed` with 202 instead of 403. Check the saved result against [the expected failure](replay/missing-grant.json).

```sh
cp -R "$copy/submitted/cohesive" "$scratch/control"
git -C "$scratch/control" apply --no-index "$PWD/$u/replay/missing-grant.patch"
if python3.13 "$u/verify_approval.py" "$scratch/control" \
    "$copy/stage/evidence/cohesive" "$scratch/control.json" proposer_removed; then
  exit 1
fi
cmp "$scratch/control.json" "$u/replay/missing-grant.json"
```

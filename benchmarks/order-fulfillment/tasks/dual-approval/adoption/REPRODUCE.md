# Reproduce the approval panel

## Regrade without provider access

Follow the [approval setup](../REPRODUCE.md) through preparation of `$root`, with its Python paths. Run the commands from the repository root with relative paths for `$u` and `$v`. Rebuild the same Cohesive CLI starter used in [#323](../participant-grants/compact/timing-trial/README.md#reproduce). Use a fresh scratch directory. These commands expect some failures and retain each one.

```sh
set -e
m="$u/adoption"
a="$u/participant-grants"
x="$a/compact"
scratch=$(mktemp -d)
gh release download eval-delivery-timing-1a401cce -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$a/stage_sdk.py" "$root" "$scratch/base" "$scratch/feed" --sdk "$x/timing-trial.json" --restaged
for name in gpt claude; do
  run="$scratch/$name"
  mkdir "$run"
  for dir in inputs stage; do ln -s "$scratch/base/$dir" "$run/$dir"; done
  python3.13 "$v/submission.py" "$run" cohesive --replay \
    --sources "$x/timing-trial/pins/sources.json" --evidence "$m/$name"
  python3.13 "$u/verify_approval.py" "$run/submitted/cohesive" \
    "$run/stage/evidence/cohesive" "$run/grades" || echo "$name panel reported a failure"
  for suite in offline membership supervised; do
    python3.13 "$v/author_tests.py" "$run" cohesive --suite "$suite" || echo "$name $suite failed"
  done
done
```

Both authors named their test `verify-partner-approval.py`. The existing runner supplies the disposable `orders_dual_recovery_verify` database. The offline executable is inherited unchanged.

## Separate diagnostic

Keep Claude's original grade. Rebuild its source and patch only the recovery key in another copy. Run just the five new scenarios and the submitted approval test.

```sh
copy="$scratch/control"
mkdir "$copy"
cp -R "$scratch/claude/submitted" "$copy/"
ln -s "$scratch/base/stage" "$copy/stage"
git -C "$copy/submitted/cohesive" apply --no-index "$PWD/$m/claude/separate-key.patch"
PYTHONPATH="$PWD/$u:$PYTHONPATH" python3.13 -c 'import verify_approval as panel; panel.membership.main(panel.NEW)' \
  "$copy/submitted/cohesive" "$copy/stage/evidence/cohesive" "$copy/grades" || echo "Key-only checks failed"
python3.13 "$v/author_tests.py" "$copy" cohesive --suite supervised || echo "Approval suite failed"

# Keep that copy. Change only the new table's version column in a second copy.
mapped="$scratch/mapped"
mkdir "$mapped"
cp -R "$copy/submitted" "$mapped/"
git -C "$mapped/submitted/cohesive" apply --no-index "$PWD/$m/claude/mapped.patch"
PYTHONPATH="$PWD/$u:$PYTHONPATH" python3.13 -c 'import verify_approval as panel; panel.membership.main(panel.NEW)' \
  "$mapped/submitted/cohesive" "$copy/stage/evidence/cohesive" "$mapped/grades"
```

## Live authoring

This requires model access, the original private database archive and matching provider fixtures. Fresh PostgreSQL dumps can differ bytewise. Regrade publicly reconstructed code as above even without the original archive.

Use the [pinned Claude runner](https://github.com/cohesivesystems/cohesive-evals/tree/c2ca1d3dde920e57ae8c429535ee1932a17601fa/cohesive_evals/harness) from the parallel fulfillment branch. The runner bridge and shared Gemini loop let the original application driver manage the same private Docker services and stop rules for all three slots. The CLI is mounted read-only. GPT uses Codex's participant shell and file edits. Claude Code and Gemini use the same shell with heredoc edits and a 24,000-byte result limit. No arm receives Cohesive MCP. Credentials stay on the host.

Set `base` to the original prepared #323 root and `binary` to the pinned Codex exec server. Choose one model name, a new directory per attempt and the exact client versions in [pins](pins). Keep interrupted attempts separately. This last command uses provider quota.

```sh
tools=$(mktemp -d)
git archive c2ca1d3dde920e57ae8c429535ee1932a17601fa cohesive_evals/harness | tar -x -C "$tools"
export PYTHONPATH="$PYTHONPATH:$PWD/relations/sequence/materialized-view/twelve/authors:$tools/cohesive_evals"
run=$(mktemp -d)
for dir in stage inputs host-only; do ln -s "$base/$dir" "$run/$dir"; done
uv run --no-project --python python3.13 --with mcp==1.30.0 --with google-genai==3.9.0 \
  python "$m/panel.py" "$name" "$run" "$binary"
```

## GPT fixture diagnostic

Use the original GPT application and change only how the submitted test restores membership.

```sh
fix="$scratch/restore"
mkdir "$fix"
cp -R "$scratch/gpt/submitted" "$fix/"
ln -s "$scratch/base/stage" "$fix/stage"
git -C "$fix/submitted/cohesive" apply --no-index "$PWD/$m/gpt/restore.patch"
python3.13 "$v/author_tests.py" "$fix" cohesive --suite supervised
```

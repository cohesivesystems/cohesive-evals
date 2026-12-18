# Fresh two-person approval after delivery guidance

Both submissions passed **14/14 independent checks**. In [#315](../guard-trial/README.md) both stopped at registration before any behavioral check could run. These are new author sessions on [Cohesive #985](https://github.com/cohesivesystems/cohesive/pull/985), separate from the [#320 replay](../guard-trial/timing/README.md) of edited copies.

## What each author chose

| | CLI | Cohesive + MCP |
|---|---|---|
| Authorization | [Extended the partner service](cohesive/submission.patch#L442-L451) | [Added a recovery service](cohesive-mcp/submission.patch#L213-L228) |
| Approval | [Check proposer, record approval and queue recovery](cohesive/submission.patch#L300-L332) | [Same steps in one atomic Process](cohesive-mcp/submission.patch#L164-L190) |
| Delivery | [RequestEffect](cohesive/submission.patch#L208-L216), [clear the key at the next expiry](cohesive/submission.patch#L345-L380) | [RequestEffect](cohesive-mcp/submission.patch#L103-L111), [replace the key after a receipt](cohesive-mcp/submission.patch#L284-L303) |

Both used `PostAs` for the authenticated actor and `ParticipantGrant.On` for the proposer's current write grant. Four concurrent approvals on two hosts produced one new commitment per arm. Both recovered a lost reply during a directory outage and preserved both audits after another incident.

Neither author tried to pass a predicate to `outstanding`. Both placed the pending conditions in `Requires` and left the starter's 1.25-second retry interval and cap with the SDK's one-second timeout. Neither exercised automatic lease calculation. CLI initially cleared the provider key when recording the receipt. The registration error led to a fix before cutoff.

## Token use

| Session | Input growth | Output | Charged | Before first edit |
|---|---:|---:|---:|---:|
| [CLI #315](../guard-trial/cohesive/public.json) | 45,552 | 14,573 | 60,125 | 34,295 |
| [CLI fresh](cohesive/public.json) | 46,172 | 14,078 | 60,250 | 40,445 |
| [MCP #315](../guard-trial/cohesive-mcp/public.json) | 47,564 | 13,255 | 60,819 | 43,499 |
| [MCP fresh](cohesive-mcp/public.json) | 46,658 | 13,688 | 60,346 | 42,200 |

The controller charges positive input growth plus output. All four sessions stopped at the first usage update over budget. Before the first completed source write, CLI spent 6,150 more charged tokens and MCP spent 1,299 fewer. MCP used 15 symbol lookups, down from 24. One observation per arm at the cutoff cannot establish savings or attribute the result to the guidance.

[CLI](cohesive/checks.json) received the eligibility and timing advice at event 26 before its first shell write at 41. [MCP](cohesive-mcp/checks.json) received them at 17 and 41 before its first file edit at 52. Positions count from one in the private traces. Charges use the last usage update by that event and include planning and inspection.

## Submitted tests

CLI passed all three suites. MCP passed its offline and membership suites. Its [approval test](cohesive-mcp/submission.patch#L541-L554) timed out at the same lock check during authoring and on the frozen submission. It expects two requests directly blocked by the winning approval. PostgreSQL can instead queue the second request behind the first waiter.

A [test-only diagnostic](cohesive-mcp/wait.patch) followed that extra link and observed [one direct waiter and two total](cohesive-mcp/wait.json). The rest of the suite passed with the original two-second deadline and unchanged application. The frozen score remains **2/3**. The original wait graph was not recorded.

CLI also invoked an older payment test outside these three suites. It expected a missing authorization and received HTTP 200. The inherited payment ledger already contains that reserved order. MCP edited three files after its last test and left the new suite out of the submission guide. The runner used its asserted database name.

## Reproduce

Follow [approval setup](../../../REPRODUCE.md) through `prepare.py`. Each arm uses its own membership checkpoint. [Pins](pins) preserve the same fixtures, guide, task, starter comments, model (`gpt-6.2-sol`), controller and 60,000 growth-token / 45-minute limits as #315. Substituting the new package and project hashes, locks and CLI digest in the earlier dispatch reproduced the new dispatch hash in each arm.

```sh
set -e
a="$u/participant-grants"
x="$a/compact"
evidence="$x/timing-trial"
scratch=$(mktemp -d)
run="$scratch/frozen"
gh release download eval-delivery-timing-1a401cce -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$a/stage_sdk.py" "$root" "$run" "$scratch/feed" --sdk "$x/timing-trial.json" --restaged
for arm in cohesive cohesive-mcp; do
  python3.13 "$v/submission.py" "$run" "$arm" --replay \
    --sources "$evidence/pins/sources.json" --evidence "$evidence/$arm"
done

# Keep all observations even if one suite fails.
status=0
for arm in cohesive cohesive-mcp; do
  python3.13 "$u/verify_approval.py" "$run/submitted/$arm" \
    "$run/stage/evidence/$arm" "$run/grades/$arm" || status=1
  for suite in offline membership; do
    python3.13 "$v/author_tests.py" "$run" "$arm" --suite "$suite" || status=1
  done
  db=orders_approval_verify
  if [ "$arm" = cohesive ]; then db=orders_approval_regression; fi
  python3.13 "$v/author_tests.py" "$run" "$arm" --suite supervised --approval-database "$db" || status=1
done
echo "Frozen suite exit status $status"
```

The frozen MCP approval suite returned nonzero. Run the diagnostic separately on a copy after the block above.

```sh
(
  set -e
  copy="$scratch/queue"
  mkdir -p "$copy/submitted"
  cp -R "$run/stage" "$copy/"
  cp -R "$run/submitted/cohesive-mcp" "$copy/submitted/"
  git -C "$copy/submitted/cohesive-mcp" apply --no-index "$PWD/$evidence/cohesive-mcp/wait.patch"
  python3.13 "$v/author_tests.py" "$copy" cohesive-mcp --suite supervised
)
```

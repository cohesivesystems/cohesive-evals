# Fresh two-person approval on the typed delivery SDK

Both authors chose the approval and delivery APIs. **Both frozen applications failed during startup.** Each author added a two-second request timeout after their last test, leaving the starter’s 1.25-second retry interval and cap. [Cohesive requires](https://github.com/cohesivesystems/cohesive/blob/1e5d80575507dc01bd2f511114a7462ace895415/src/adapters/Cohesive.Adapters.Postgres.Integrations/PostgresEntityDelivery.cs#L17-L41) at least 250 ms beyond the timeout for recording. All 14 scenarios per arm stopped at setup. Neither submission earned a behavioral pass.

## What changed from [#307](../README.md)

| Session | Input growth | Output | Charged | Before first edit | Stop |
|---|---:|---:|---:|---:|---|
| [CLI #307](../cohesive/public.json) | 35,236 | 23,274 | 58,510 | 26,651 | Completed |
| [CLI fresh](cohesive/public.json) | 45,552 | 14,573 | 60,125 | 34,295 | Budget |
| [MCP #307](../cohesive-mcp/public.json) | 49,903 | 10,942 | 60,845 | 42,268 | Budget |
| [MCP fresh](cohesive-mcp/public.json) | 47,564 | 13,255 | 60,819 | 43,499 | Budget |

- **CLI** moved from custom SQL and a worker to [actor-bound commands](cohesive/submission.patch#L336-L345) and a [decision effect](cohesive/submission.patch#L97-L111). After the SDK rejected a write clearing a retained key, the author used the explicit [consumed-key path](cohesive/submission.patch#L265-L274). This required a separate decision projection and a refusal binding even though recovery expects a receipt.
- **MCP** kept [actor-bound commands](cohesive-mcp/submission.patch#L308-L316) and a [request effect](cohesive-mcp/submission.patch#L89-L102). This time the [completion guard](cohesive-mcp/submission.patch#L183-L193) includes `NeedsReview` and checks for a key and missing receipt. It retains both values on completion.

The [CLI trace summary](cohesive/checks.json) and [MCP trace summary](cohesive-mcp/checks.json) use one-based positions in the private transcripts. Both authors tried a predicate in `outstanding`, which takes a direct Boolean field. Both removed it after a generic field-selector error. The transition already supplied the pending conditions.

CLI looked up the delivery settings at event 103 and changed the timeout at 111. MCP saw the same properties at 102 and edited them at 121. Both lookups described the fields individually but omitted the default durations and their minimum separation. Neither author ran another command before the controller stopped. One session per arm at the cutoff cannot establish typical cost or a causal SDK effect.

## Separate timeout controls

In fresh copies remove [one CLI line](cohesive/timeout.patch) and [one MCP line](cohesive-mcp/timeout.patch). This restores the one-second SDK default without changing the retry policy, domain code, tests or five-second recovery deadline.

| Copy | Independent checks | Approval checks (included) | Author suites |
|---|---:|---:|---:|
| [CLI](cohesive/timeout.json) | 13/14 | 5/5 | 3/3 |
| [MCP](cohesive-mcp/timeout.json) | 14/14 | 5/5 | 3/3 |

Both copies produced one fresh commitment across four approvals on two hosts. They recovered during the directory outage and retained both incident audits. CLI missed the inherited `recovered-reservation` deadline. The final response showed `Reserved` at revision 1. The cause is unresolved. A separate sequential repeat of that scenario passed in both arms. It does not replace the first observation.

Both frozen offline suites passed. The live suites stopped at migration. Two initial membership checks hit Elasticsearch readiness timeouts before reaching migration, then reached the same registration error on separate reruns. A shell argument error in the first suite launcher was corrected before collecting these suite grades.

## Reproduce

Follow the [approval setup](../../../REPRODUCE.md) through `$root`. The dispatches used the same source, starter comments, task, guide, provider archives, database, execution server, model and 60k growth / 45-minute limits as #307. Replacing the source manifest and CLI digest in each original dispatch reproduced the [new dispatch hashes](pins). Only SDK packages, project references and locks changed inside each starter. The independent replay accepts a fresh database dump shared across arms.

```sh
set -e
a="$u/participant-grants"
x="$a/compact"
evidence="$x/guard-trial"
scratch=$(mktemp -d)
run="$scratch/frozen"
copy="$scratch/control"
gh release download eval-typed-receipt-1e5d8057 -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$a/stage_sdk.py" "$root" "$run" "$scratch/feed" --sdk "$x/guard-trial.json" --restaged
mkdir -p "$copy/submitted"
cp -R "$run/stage" "$copy/"
for arm in cohesive cohesive-mcp; do
  python3.13 "$v/submission.py" "$run" "$arm" --replay \
    --sources "$evidence/pins/sources.json" --evidence "$evidence/$arm"
  cp -R "$run/submitted/$arm" "$copy/submitted/"
  git -C "$copy/submitted/$arm" apply --no-index "$PWD/$evidence/$arm/timeout.patch"
done

# Keep every result, including the expected startup failures on the frozen trees.
set +e
for dir in "$run" "$copy"; do
  for arm in cohesive cohesive-mcp; do
    python3.13 "$u/verify_approval.py" "$dir/submitted/$arm" \
      "$dir/stage/evidence/$arm" "$dir/grades/$arm"
    for suite in offline membership supervised; do
      if [ "$arm/$suite" = cohesive-mcp/supervised ]; then
        python3.13 "$v/author_tests.py" "$dir" "$arm" --suite supervised --approval-database orders_approval_verify
      else
        python3.13 "$v/author_tests.py" "$dir" "$arm" --suite "$suite"
      fi
    done
  done
done
```

For a single reservation repeat append `reservation` to the verifier command and use a fresh output **file** in place of the grades directory.

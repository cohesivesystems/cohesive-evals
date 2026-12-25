# Two-person approval on the participant grant SDK

[Approval examples with unchanged starters](discovery/README.md) · [Grouped examples with inline starter comments](compact/README.md) · [Delivery guard replay](compact/replay/README.md) · [Fresh sessions on the typed delivery SDK](compact/guard-trial/README.md) · [Derived retry interval](compact/guard-trial/timing/README.md) · [Fresh sessions after delivery guidance](compact/timing-trial/README.md)

Only the [MCP submission](cohesive-mcp/submission.patch#L290-L303) used the new APIs. It bound the authenticated caller with `PostAs` and `IActorCommand`. Its [approval Process](cohesive-mcp/submission.patch#L181-L213) returns early on a matching retry. On first acceptance, `ParticipantGrant.On` checks the persisted proposer's current write grant before recording approval and queuing recovery in one transaction.

The [CLI submission](cohesive/submission.patch#L216-L355) used ASP.NET routes and Npgsql. It locked both grants with `FOR SHARE` and updated the delivery fields and observation version directly. Both extended the inherited SDK delivery worker.

## Comparison with [#292](https://github.com/cohesivesystems/cohesive-evals/pull/292)

| Session | Input growth | Output | Charged | Before first edit | Stop | App +/− | Tests +/− |
|---|---:|---:|---:|---:|---|---:|---:|
| [CLI #292](../results/cohesive/public.json) | 43,403 | 16,953 | 60,356 | 31,097 | Budget | 265/4 | 269/8 |
| [CLI fresh](cohesive/public.json) | 40,748 | 17,375 | 58,123 | 34,168 | Completed | 244/5 | 247/8 |
| [MCP #292](../results/cohesive-mcp/public.json) | 50,701 | 9,414 | 60,115 | 44,106 | Budget | 252/2 | 35/8 |
| [MCP fresh](cohesive-mcp/public.json) | 50,876 | 9,638 | 60,514 | 48,946 | Budget | 191/5 | 205/8 |

CLI spent 2,233 fewer charged tokens. MCP spent 399 more, added 61 fewer application lines and wrote a live approval suite. It hit the budget before updating the submission guide. Both MCP sessions stopped at the first usage update over budget. Their totals cannot tell us how many tokens the authors needed to finish.

Charged tokens include positive input growth plus all output. “Before first edit” uses the last reported charge before the first completed file change event. It includes planning and inspection. Counts use `git apply --numstat` for `src/` and `tests/`.

## Discovery

- The MCP author searched the packaged `Cohesive.Api.Execution` XML for `membership|authoriz`. The shell returned both API names before the first MCP call. MCP `learn` found no example for either `PostAs` or `ParticipantGrant`. It returned an example for `RequestEffect`. A later `workspace` call inspected Processes.
- The CLI author searched the adapter and membership documentation. Neither new API name appeared in the recorded tool responses. The SDK includes an example in the API execution package README.
- One author per arm cannot establish an MCP effect. The two arms also inherited different qualified membership implementations. Compare each with its own earlier session.

## Checks

[CLI](cohesive/checks.json) and [MCP](cohesive-mcp/checks.json) matched all 14 original scenario results. Four concurrent approvals from two hosts produced one fresh partner commitment. Each grant removal blocked approval until the grant was restored. Both applications recovered the receipt during a staffing outage and preserved the audit history through another incident.

The first grading pass was interrupted after two checks per arm. We reran the full panel on the same frozen trees. Each arm also passed its offline, live membership and supervised approval suites. The MCP approval script asserts the database name `orders_dual_recovery_verify`. The runner supplies that clone because the author left the new command out of its guide.

The discovery entries record the first occurrence of each API name in completed shell or MCP responses, with one-based event positions in the private transcripts. The public reports retain transcript hashes.

## Reproduce the frozen runs

Start after [preparing the approval starters](../REPRODUCE.md), with `$root`, `$u`, `$v` and the same Python environment. Each arm received its original application, tests, guide, task and fixtures. We updated only SDK packages, project references, locks and the CLI and MCP tools to [c5b1280a](https://github.com/cohesivesystems/cohesive/releases/tag/eval-participant-grants-c5b1280a). Neither workspace contained the post-session replay. The original dispatch hashes matched after substituting only the source manifests and CLI digest.

Each author ran once in a fresh Codex 0.169.0 session with `gpt-6.2-sol`, 60,000 charged tokens and 45 minutes. [Pinned inputs](pins/sources.json) and [CLI](pins/cohesive.json) and [MCP](pins/cohesive-mcp.json) dispatches were sealed before inference. These commands reconstruct and grade without calling a model.

```sh
a="$u/participant-grants"
scratch=$(mktemp -d)
run="$scratch/trial"
gh release download eval-participant-grants-c5b1280a -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$a/stage_sdk.py" "$root" "$run" "$scratch/feed" --restaged
for arm in cohesive cohesive-mcp; do
  python3.13 "$v/submission.py" "$run" "$arm" --replay \
    --sources "$a/pins/sources.json" --evidence "$a/$arm"
  python3.13 "$u/verify_approval.py" "$run/submitted/$arm" \
    "$run/stage/evidence/$arm" "$run/grades/$arm"
  for suite in offline membership supervised; do
    python3.13 "$v/author_tests.py" "$run" "$arm" --suite "$suite"
  done
done
```

The recorded sessions used the original database digest. `--restaged` permits a fresh PostgreSQL dump of the same fixture for reproduction. Both arms must receive identical dump bytes.

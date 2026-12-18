# Grouped examples and starter comments

Both authors saw the API names in their first source search. As in [#301](../discovery/README.md), only the MCP arm used the approval binding. The MCP author retrieved less duplicate code but exhausted the same budget.

| Session | Input growth | Output | Charged | Before first source write | Stop |
|---|---:|---:|---:|---:|---|
| [CLI #301](../discovery/cohesive/public.json) | 23,216 | 11,648 | 34,864 | 17,683 | Completed |
| [CLI fresh](cohesive/public.json) | 35,236 | 23,274 | 58,510 | 26,651 | Completed |
| [MCP #301](../discovery/cohesive-mcp/public.json) | 48,468 | 12,402 | 60,870 | 41,903 | Budget |
| [MCP fresh](cohesive-mcp/public.json) | 49,903 | 10,942 | 60,845 | 42,268 | Budget |

## Discovery and adoption

[Four starter comments](starter.patch) point to examples beside the partner service and its delivery worker. [SDK #966](https://github.com/cohesivesystems/cohesive/pull/966) groups approval aliases and excerpts the Process separately. This is a combined change with one fresh session per arm. We cannot separate the two effects or infer a typical token cost.

- [CLI code](cohesive/submission.patch#L136-L207) uses the existing identity context and membership directory, then [locks grants in Npgsql](cohesive/submission.patch#L231-L300) and runs a [custom worker](cohesive/submission.patch#L397-L468). The author used reflection to explore `OperationContext` and ran no SDK snippet command. The 23,646 extra charged tokens comprise 12,020 more input growth and 11,626 more output.
- [MCP code](cohesive-mcp/submission.patch#L302-L312) uses `PostAs`, `IActorCommand` and `ParticipantGrant.On`. Its [Process](cohesive-mcp/submission.patch#L182-L209) handles same-actor replay before checking the original proposer. It adds [one request effect](cohesive-mcp/submission.patch#L90-L110) to the existing delivery worker and reuses the reservation provider.

| Discovery in the MCP arm | #301 | Fresh |
|---|---:|---:|
| MCP symbol lookups | 29 | 18 |
| MCP learn requests | 7 | 0 |
| CLI snippet commands | 0 | 10 |
| Total across these channels | 36 | 28 |
| Successful example or guide responses / unique bodies | 6 / 4 | 9 / 9 |
| Characters in those responses | 21,972 | 8,892 |

The author ran `cohesive snippet PostAs` and `cohesive snippet ApproveCard` in the same shell call. No full guide was requested. The only missing snippet was `IdentityServiceInvocationAuthorization`. Both lookups of `PostgresDeliveryOptions` fetched distinct pages. Input growth rose by 1,435 tokens while output fell by 1,460. The controller stopped on the first usage update crossing 60,000 in each MCP run.

Counts exclude general shell exploration. Successful CLI snippets were recomputed from the pinned CLI and matched against recorded output. Characters exclude wrappers, errors, symbol responses and unrelated command output. They cannot be converted into per-call token charges. [CLI evidence](cohesive/checks.json) and [MCP evidence](cohesive-mcp/checks.json) record one-based private trace positions. Before first source write uses the last usage update before editing the submitted tree. MCP wrote files via shell from event 49 and emitted no structured file change.

## Qualification

Each frozen submission passed all 14 independent scenarios plus its offline, membership and supervised recovery suites. We reconstructed both submitted source trees from the exported patches. Four concurrent approvals across two hosts produced one fresh partner commitment per arm. Both retained two audit records over two incidents. After the lost reply, the CLI worker could [look up a receipt by key](cohesive/submission.patch#L420-L449). We observed one POST in each arm, down from four for CLI in #301. Attempt counts can vary on replay. The original oracle checks a stable key and one commitment.

## Reproduce without inference

Use [the approval setup](../../REPRODUCE.md) and its Python environment. We sealed the [inputs](pins/sources.json) before running Codex 0.169.0 with `gpt-6.2-sol`, a 60,000-token growth budget and 45 minutes. Each dispatch matched [#301](https://github.com/cohesivesystems/cohesive-evals/pull/301) after replacing the SDK-dependent source manifest, including the comments, and CLI digest. The task, guide, application behavior, tests and fixtures stayed fixed.

```sh
a="$u/participant-grants"
x="$a/compact"
scratch=$(mktemp -d)
run="$scratch/trial"
gh release download eval-compact-participant-c3d235c1 -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$a/stage_sdk.py" "$root" "$run" "$scratch/feed" --sdk "$x/sdk.json" --restaged
for arm in cohesive cohesive-mcp; do
  python3.13 "$v/submission.py" "$run" "$arm" --replay \
    --sources "$x/pins/sources.json" --evidence "$x/$arm"
  python3.13 "$u/verify_approval.py" "$run/submitted/$arm" \
    "$run/stage/evidence/$arm" "$run/grades/$arm"
  for suite in offline membership supervised; do
    python3.13 "$v/author_tests.py" "$run" "$arm" --suite "$suite"
  done
done
```

Both sessions started from the original database dump. Reproduction allows a fresh dump shared by both arms.

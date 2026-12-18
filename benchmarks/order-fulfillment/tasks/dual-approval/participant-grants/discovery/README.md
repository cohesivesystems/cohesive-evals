# Can authors find the approval binding?

The MCP author retrieved the new example and used the same APIs as in [#298](https://github.com/cohesivesystems/cohesive-evals/pull/298). The CLI author again wrote the authorization and transaction logic directly. Both targeted MCP calls now returned the example. We observed no change in which arm adopted the binding.

| Session | Input growth | Output | Charged | Before first source edit | Stop |
|---|---:|---:|---:|---:|---|
| [CLI #298](../cohesive/public.json) | 40,748 | 17,375 | 58,123 | 34,168 | Completed |
| [CLI fresh](cohesive/public.json) | 23,216 | 11,648 | 34,864 | 17,683 | Completed |
| [MCP #298](../cohesive-mcp/public.json) | 50,876 | 9,638 | 60,514 | 48,946 | Budget |
| [MCP fresh](cohesive-mcp/public.json) | 48,468 | 12,402 | 60,870 | 41,903 | Budget |

One fresh session per arm. Each inherited its own qualified implementation. Compare each arm with its own earlier session. The controller stops on the usage update crossing 60,000, which explains the overruns. Tool calls and response sizes cannot identify exact per-call token charges.

## What changed in the submissions

- [CLI](cohesive/submission.patch#L93-L203) locked both grants with Npgsql and exposed ASP.NET routes. It added a [separate worker](cohesive/submission.patch#L259-L355) to resend a stored key. The previous CLI author extended the SDK worker. The fresh author tried looking up the directory in the absent `~/.nuget` and searched `/tmp/nuget` after writing both files. No recorded tool output contained the new API names.
- [MCP](cohesive-mcp/submission.patch#L255-L268) bound both authenticated actors with `PostAs`. [The Process](cohesive-mcp/submission.patch#L300-L325) checks self-approval and accepted retries before the transition that requires the proposer’s current write grant. It adds a [request effect](cohesive-mcp/submission.patch#L95-L108) to the existing worker.
- In #298 a package XML search surfaced the API names and both targeted MCP example calls failed. This time an unsuccessful `learn(example: "DecisionEffect")` listed the new examples at event 12. Events 18–20 returned the same 1,408-character example for `IActorCommand`, `PostAs` and `ParticipantGrant`. Event 22 returned the full 16,580-character guide. The author made 29 symbol lookups and seven guide or example calls. Three startup attempts exposed an identity mapping error, an invalid field selector and an unsupported delivery guard before the author corrected them.

First edit uses the last completed usage update before the first observed source write. The fresh CLI author wrote `PartnerRecovery.cs` through a shell command at event 24. Its first structured `fileChange` came later at event 66. Other sessions first edited via `fileChange`. Event numbers refer to the one-based private traces whose hashes are in the public reports.

## Qualification

[CLI](cohesive/checks.json) and [MCP](cohesive-mcp/checks.json) each passed all 14 independent scenarios and the offline, live membership and supervised approval suites. Both retained two audit records across separate incidents. Removing either grant blocked a first approval.

Four concurrent approvals from two hosts produced one new partner commitment per arm despite a lost reply. The CLI worker sent four POSTs with the same key. The MCP worker sent one. Both #298 workers sent one. This was the only difference in the scenario observations. The original oracle checks every attempted key and the final ledger. The evidence test records the observed POST counts for each run separately. Timing can change the attempt count on replay.

## Replay without inference

Use [the original approval setup](../../REPRODUCE.md) and its `$root`, `$u`, `$v` and Python environment. [SDK #963](https://github.com/cohesivesystems/cohesive/pull/963) updates discovery on top of #953. The [SDK pin](sdk.json) starts from the same #292 archives as #298. Each dispatch matched #298 after substituting the SDK-dependent source manifest and CLI digest. We sealed the [inputs](pins/sources.json) before authoring with Codex 0.169.0, `gpt-6.2-sol`, 60,000 charged tokens and 45 minutes. Both arms used the original database bytes. Replay allows a fresh dump of the same fixture shared by both arms.

```sh
a="$u/participant-grants"
x="$a/discovery"
scratch=$(mktemp -d)
run="$scratch/trial"
gh release download eval-participant-discovery-1cc3418c -R cohesivesystems/cohesive -D "$scratch/feed"
python3.13 "$a/stage_sdk.py" "$root" "$run" "$scratch/feed" --sdk "$x/sdk.json" --restaged
for arm in cohesive cohesive-mcp; do
  python3.13 "$v/submission.py" "$run" "$arm" --replay \
    --sources "$x/pins/sources.json" --evidence "$x/$arm"
  python3.13 "$u/verify_approval.py" "$run/submitted/$arm" \
    "$run/stage/evidence/$arm" "$run/grades/$arm"
  for suite in offline membership; do
    python3.13 "$v/author_tests.py" "$run" "$arm" --suite "$suite"
  done
done
python3.13 "$v/author_tests.py" "$run" cohesive --suite supervised
python3.13 "$v/author_tests.py" "$run" cohesive-mcp --suite supervised \
  --approval-database orders_partner_approval_verify
```

The MCP author used the same test filename as #298 but asserted a different disposable database name. The runner supplies that name without editing the submitted test.

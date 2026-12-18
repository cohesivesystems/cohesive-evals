# Restoring the recovery guard

This replays [#307](../README.md) after the author sessions with [Cohesive #976](https://github.com/cohesivesystems/cohesive/pull/976). Both copies use [SDK 1e5d8057](https://github.com/cohesivesystems/cohesive/releases/tag/eval-typed-receipt-1e5d8057). The CLI author wrote a custom worker, so only packages, project pins and locks change there.

In the MCP copy, [restore the guard](predicate.patch) from the first edit (event 49, removed at 61) and [enable durable parking reasons](parking.patch) on the partner table. The SDK uses the state terms for dispatch. It checks the incoming reference at completion.

```csharp
.Requires((row, _) => row.RecoveryState == PartnerRecoveryState.NeedsReview && row.RecoveryKey != "" &&
    row.RecoveryReceipt == "", (_, _) => false)
```

Keep the submitted key lifetime. Completion retains the provider key so the worker can verify it alongside the receipt. The next replacement clears the old key. The [two controls](controls.json) isolate the original failures on disposable MCP copies.

| SDK | Change | Observed at registration after successful build |
|---|---|---|
| c3d235c1 | Restore only the guard | Rejected the enum comparison |
| 1e5d8057 | Also [clear the key at completion](clear-key.patch) | Rejected the write to `RecoveryKey` before dispatch |

## Qualification

Each arm passed all 14 independent scenarios and its offline, membership and supervised recovery suites. All recorded scenario observations matched #307. Four approvals across two hosts led to one new partner commitment and one observed POST per arm. After the lost reply, each recovered during the membership outage and retained separate audits for two incidents. The five-second recovery deadline was unchanged.

[Evidence](checks.json) references the frozen checks by digest. The transport count is an observation. The oracle requires a stable key and a single new commitment. The SDK PostgreSQL tests exercise inspection of parked rows after restart. The application replay exercises successful recovery. No new author session ran, so this cannot measure discovery or token savings.

## Reproduce

Follow [#307](../README.md#reproduce-without-inference) through reconstruction of both submissions, retaining `$run` and the same shell environment. The replay verifies the frozen inputs, release digests and [resulting trees](sdk.json) and runs both controls before grading.

```sh
set -e
trial=$(mktemp -d)
gh release download eval-typed-receipt-1e5d8057 -R cohesivesystems/cohesive -D "$trial/feed"
copy="$trial/replay"
python3.13 "$u/replay_approval.py" "$run" "$trial/feed" "$copy" --delivery
for arm in cohesive cohesive-mcp; do
  python3.13 "$u/verify_approval.py" "$copy/submitted/$arm" \
    "$copy/stage/evidence/$arm" "$copy/grades/$arm"
  for suite in offline membership supervised; do
    python3.13 "$v/author_tests.py" "$copy" "$arm" --suite "$suite"
  done
done
```

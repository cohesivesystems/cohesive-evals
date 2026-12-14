# Portable settlement requests

The [change](effects.patch) moves the capture and refund declarations into the processor model. The host binds them to PostgreSQL and HTTP. It deletes the separate worker file. Compared with the [first entity worker](ENTITY-DELIVERY.md), the net change is **two additional application lines**. The benefit here is that the transition supplies the eligibility checks and we can inspect those checks offline.

```csharp
RefundEffect = domain.PaymentSettlements.RequestEffect(Refund,
    key: s => s.RefundKey, input: s => new(s.CaptureReference),
    record: domain.SettlementTransitions.RecordRefund,
    receipt: s => s.RefundReference, reference: r => r.Reference,
    outstanding: s => s.RefundRequested);
```

The flag records an obligation. The merchant can owe a refund before receiving the capture reference. The state guard on `RecordRefund` requires a confirmed capture and an empty refund reference. The [SDK](https://github.com/cohesivesystems/cohesive/pull/720) uses these conditions to select work. The transition runs in full with the actual reply under the row lock. Keys, inputs and intent must remain stable once eligible. Revocation would need separate tracking and reconciliation.

## Evidence

- [Offline table](Effects.cs) checks both requests on five legal settlement states, then exercises valid and empty replies through Transition Assurance. Removing the capture prerequisite only from `RecordRefund` causes the waiting state to fail the independent eligibility check.
- [Live upgrades](effects.json) replace each of three earlier workers after a lost capture reply and after a lost refund reply. Every run retains one capture and one refund across three crashes and 20 submissions. The [wrong-key control](effects-control.json) issues a second refund and fails `recovered-retry-ledger`.
- Original settlement, 64 seeded HTTP replays, pending retries, payment recovery, 3,452 lifecycle observations, authorization and bounded simulation matched. An early setup registered the worker with the endpoints and required a provider in the authorization-only host. Moving registration to the application host restored all five cases with the original fixture.

The submitted offline tests passed on all three restores. The submitted integration test missed its five-second deadline for the refund commit after restart on the first run (line 172). It passed on both fresh reruns with the same deadline and binaries. The cause remains undetermined. The independent grades and [all three submitted test results](effects.json) are reported separately.

This maintainer replay leaves the submissions and scores frozen. The offline table exercises the actual declarations. The separate simulation checks a bounded model. The ledger supplies independent evidence of provider effects.

## Reproduce

Reconstruct [the previous worker](ENTITY-DELIVERY.md#reproduce) through `$trial/entity` and retain the same shell. Download the [prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-effects-1edab867) and run upgrades serially.

```sh
gh release download eval-effects-1edab867 -R cohesivesystems/cohesive -D "$trial/effects-feed"
python3.13 - "$trial" "$replay/refund-replay" <<'PY'
"""Upgrade a copy and stage each predecessor with the exact same replacement."""
from pathlib import Path
from shutil import copytree
import sys
from sdk_release import upgrade
from warehouse_replay import apply

trial, evidence = map(Path, sys.argv[1:])
app = copytree(trial / "entity", trial / "effects")
apply(app, evidence / "effects.patch")
upgrade(app, trial / "effects-feed", "5ab746ae",
        "c694806b8280c586b107633da90fc7816f850a4af8f0004a95244eb6b11de937", include_tests=True)
for name in ("atomic", "dispatch", "entity"):
    old = copytree(trial / name, trial / f"from-{name}")
    copytree(app, old / "replacement")
PY
for previous in atomic dispatch entity; do
    for point in capture refund; do
        python3.13 "$d/warehouse_grade.py" settlement "$trial/from-$previous" "$input" \
            "$trial/$previous-$point.json" --migration-arg=--migrate-only --settlement-upgrade-after "$point"
    done
done
```

For the live control, change only `key: s => s.RefundKey` to `key: s => s.CaptureKey` in the replacement's `PaymentSettlement.cs` under `from-entity`. Repeat the refund cut with a separate output path. For ordinary grades use the MCP input and `$trial/effects`.

Run inspection in a separate copy. Only this copy grants the test assembly access to the internal processor.

```sh
cp -R "$trial/effects" "$trial/inspection"
cp "$replay/refund-replay/Effects.cs" "$trial/inspection/tests/Fulfillment.Tests/Program.cs"
(
    cd "$trial/inspection"
    echo '[assembly: System.Runtime.CompilerServices.InternalsVisibleTo("Fulfillment.Tests")]' \
        > src/Fulfillment.Application/InspectionAccess.cs
    dotnet restore tests/Fulfillment.Tests --locked-mode --configfile NuGet.config
    dotnet run --project tests/Fulfillment.Tests --no-restore
)
```

For the offline control remove `row.CaptureReference != "" &&` from the first guard on `RecordRefund` in the inspection copy and rerun. Require an eligibility mismatch on the requested refund with no capture reference. Build or setup failures are inconclusive.

# Payment starter with typed commands and provider decisions

Start from the payment application supplied to both [#264](https://github.com/cohesivesystems/cohesive-evals/pull/264) authors, before either added settlement. The [published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-subject-body-382dca66) comes from [Cohesive #831](https://github.com/cohesivesystems/cohesive/pull/831). This is a maintainer-authored checkpoint. It contains no capture or refund implementation and provides no evidence about agent adoption.

| Responsibility | In #264 | In this checkpoint |
|---|---|---|
| Admission | Manual POST, Process invocation and terminal status decoding | [One subject group](starter/authorization.patch#L117) binds the order ID and JSON amount, invokes the same atomic Process and protects the status read |
| Processor decision | Poll pending rows, call the provider, retry and persist a disposition | [Decision effect](starter/authorization.patch#L183) derives pending work from the completion guard. The app maps success and a recognized decline. The worker checks the key and retained decision |
| Storage | Mapped authorization row and retry timestamp | [Repeatable migration](starter/authorization.patch#L329) adds a key pin and attempt count. The original provider key remains the selector for outstanding work |

The app keeps strict amount decoding, including duplicate-property rejection and exact integral amounts. It also owns the provider contract, USD payload, terminal decision mapping, local demo grants and delivery settings. The worker uses a one-second provider timeout, a 1.25-second lease and up to 16 deliveries per batch. Provider deduplication still matters.

## Qualification

| Independent check | Result |
|---|---|
| [Lost approval](starter/grade.json) and [lost decline](starter/decline-fault.json) | 16 and 8 racing POSTs respectively. Each recorded decision reached local revision 1 |
| [Wire replay](starter/wire.json) | 64 commands in four restart groups, two authorizations and four declines |
| [Existing terminal orders](starter/upgrade.json) | Two migrations, four successful replays and four amount conflicts. The original references and ledgers remained unchanged |
| Replace #264 after a [committed approval](starter/upgrade-approval.json) or [committed decline](starter/upgrade-decline.json) | Both schedules passed with the original payment assertions. The old process was killed while its local status was pending. The replacement migrated the same database before the reply became available |

The first four reports match the previous checkpoint byte for byte. The two replacement reports add the handoff point. The processor ledger checks durable decisions. It cannot rule out repeated transport attempts.

## Reproduce

Use the [settlement-11 reconstruction](../../../settlement/README.md#settlement-after-modernizing-payment-authorization) through the step that produces `trial/inputs/cohesive-mcp/work`. Leave that input untouched. From the repository root run

```sh
f=cross-layer/order-fulfillment/full-stack
d="$f/driver"
export PYTHONPATH="$PWD:$PWD/$d:$PWD/$f/remainder:$PWD/$f/ranked"
out=$(mktemp -d)
gh release download eval-subject-body-382dca66 -R cohesivesystems/cohesive -D "$out/feed"
python3.13 "$f/settlement/discovery_pair.py" bound-authorization \
  "$trial/inputs/cohesive-mcp/work" "$out/feed" "$out" --qualify
for result in "$out"/reports/*.json; do
  cmp "$result" "$d/evidence/settlement-12/starter/$(basename "$result")" || exit 1
done
```

Omit `--qualify` to rebuild only. The driver checks the original dispatch, [release manifest](release.json), package hashes, [patch and resulting tree](starter/delta.json), including both offline locks. The application is in `$out/work`. The inherited guide still shows its historical version. To run that example separately, substitute the new package version in a disposable copy.

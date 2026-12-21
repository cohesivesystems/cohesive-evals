# P4 · Safe fallback across stock providers

[Product request](task.md) · [Independent grader](verify_fallback.py) · [P3 parents](../capabilities/README.md) · [SDK draft](https://github.com/cohesivesystems/cohesive/pull/1258)

A provider that disappears after a POST might already hold the stock. A
different account can accept the same key independently. Switching requires
a promise from the first account that this key cannot have a commitment,
now or later. The provider must retain and replay that decision.

**[Durable recovery replay](durable/README.md)** adds a stronger crash check.
The newer SDK records a confirmed refusal before contacting the alternate.
The three implementations below describe the original P4 checkpoint.

## Three implementations

| Application | What survives a crash | How the next account becomes reachable |
|---|---|---|
| [Conventional C#](conventional.patch) | The current account, optional alternate and decline flag in the reservation row. | A conditional update consumes the alternate only when the key and current account still match and no receipt is present. The worker reads the new account on its next pass. |
| [Cohesive](cohesive.patch) | The pinned plan, then the winning single-account identity and receipt or a decline flag. | The SDK replays the frozen order, verifies each prior refusal and projects the final decision through the registered entity transition. |
| [Alchemy Domain](alchemy.patch) | A Requested event with the original route, then Refused events that advance or exhaust the accounts. | The policy and startup recovery run the same settlement loop. The aggregate ignores repeated refusals from a superseded account. |

The fixture has two accounts. The conventional and Alchemy references store
one alternate. The SDK supports a longer ordered set. These are development
references with different implementation choices, without author sessions
or performance measurements.

### What the SDK takes over

```csharp
var fallback = new RequestProviderFallback<PartnerIntent, PartnerReceipt, Refusal>(
    accounts, (key, no) => no.Key == key && no.Code == "NotAccepted");
routes.Bind(reserve, fallback,
    accepted: win => !string.IsNullOrWhiteSpace(win.Receipt.Reference)
        ? new Settlement(win.Receipt.Reference, win.Identity, false)
        : throw new JsonException("Missing receipt."),
    exhausted: _ => new Settlement("", "", true));
```

The host declares the trusted offers, request and failure schemas, HTTP
mapping, evidence predicate and result projections. Admission stores
`decision.PinFallback(key)` with the immutable request. The SDK handles
ordered lookup and submission, typed refusal validation through the
predicate, and receipt delivery under the existing row-version check.
The application maps the winning identity to `return_key` and uses it as
the release effect key. Confirmed legacy rows inherit the existing identity.

The original SDK has an availability tradeoff. If a refusal was observed and a later
receipt was lost, the SDK needs the earlier account to replay the refusal
before it can recover the later receipt. The other two implementations can
resume from a locally persisted refusal. Once the winner is retained, all
three can release directly while the original account is unavailable.

## Evidence

The contract, fault fixture and independent schedule were committed at
`ad641db18` before implementation. The first conventional and Cohesive
attempts exposed a grader error at `cross-account`. It incorrectly required
the second account's own refusal to come from a different account.
`1e4a71c68` corrected this assertion and added tests for double refusal,
early lookup and key rotation. The product contract and provider schedule
are unchanged. All controls and final grades use the corrected verifier.

| Reference | P4 commitments including two inherited North holds | P4 forced stops | Retained grades |
|---|---|---|---|
| [Conventional](conventional-results.json) | North 6, South 1 | 3 | P3, P2, cancellation and P1 |
| [Cohesive](cohesive-results.json) | North 6, South 1 | 3 | P3, P2, cancellation and P1 |
| [Alchemy](alchemy-results.json) | North 6, South 1 | 3 | P3, P2, cancellation and P1 |

Each unmodified P3 parent fails at `alternate-commit`. The seven new orders
exercise a lost alternate receipt, a lost primary receipt, an incorrect
refusal key, an incorrect refusal code, an ineligible alternate, exhaustion
of both accounts and a lost refusal reply with reversed selection. Five
orders have exactly one commitment each, two have no commitment. The
independent ledgers check every key and order, including unsuccessful
lookups. The private fixtures on one Docker kernel use monotonic timestamps
to check that a valid refusal was issued before any call to the next account.
The timestamps cannot prove receipt by the client. The lost-refusal case
separately withholds the response and requires reconciliation.

A [planted control](challenge_fallback.py) performs a premature North
lookup before South has refused. The stock commitments still match. The
[attempt-order check](early.json) detects the premature read.

Each fresh restore reruns the retained schedules, including eight cancellation
races and the earlier lost reservation and release replies. The [offline
probe](Inspect.cs) additionally checks both possible winners, pending
cancellation, terminal refusal, decision readback, receipt immutability and
release eligibility in the [same Cohesive application](inspection.json).
The benchmark checks committed effects and attempts separately. It allows
multiple transport attempts for an individual key.

## Reproduce

Start with the [P3 outputs](../capabilities/README.md#reproduction) and
the same historical handoffs. Use Python 3.11 and a fresh output directory.
The Cohesive driver verifies the [published evaluation feed](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f673f357)
and refreshes the application lock offline.

```bash
set -e
export PYTHONPATH="$PWD"
p=benchmarks/order-fulfillment/tasks/provider-routing
f="$p/fallback"
feed="$scratch/f673f357"
gh release download eval-sdk-f673f357 --repo cohesivesystems/cohesive --dir "$feed"
for arm in conventional cohesive alchemy; do
  handoff="$scratch/p1-$arm"
  if [ "$arm" = alchemy ]; then handoff="$temp/run/routing"; fi
  args=()
  if [ "$arm" = cohesive ]; then args=(--feed "$feed"); fi
  python3.11 "$f/predecessor.py" "$arm" "$scratch/p3-$arm/work" "$handoff" "$scratch/$arm-control.json"
  python3.11 "$f/qualify_fallback.py" "$arm" "$scratch/p3-$arm/work" "$handoff" \
    "$scratch/p4-$arm" "$scratch/$arm-control.json" "${args[@]}"
done
python3.11 "$f/inspect_fallback.py" "$scratch/p4-cohesive" "$scratch/inspection.json"
python3.11 "$f/challenge_fallback.py" "$scratch/p3-conventional/work" "$scratch/p1-conventional" \
  "$scratch/p4-conventional/work" "$scratch/early.json"
python3.11 -m unittest discover -s "$p"
```

Tests validate committed evidence. Compare replays by named obligations,
since exact retry counts and the winners of concurrent races can vary.

# C6 · Withdraw a pending reservation transfer

The [contract](task.md), [independent checks](withdrawal_checks.py), runner and
negative controls were frozen at `0311de0a9` before changing the C5 references.
All three C5 applications returned 404 instead of 401 on the first anonymous
probe of the missing endpoint. Those baseline failures establish that the
endpoint is new. The [ledger controls](test_withdrawal.py) independently
reject an omitted, duplicated, misdirected or unearned reversal, a changed
ticket or key, a release and lost original stock.

## What is being cancelled

The warehouse edit already committed. Customers keep the notification. The
operator withdraws only the transfer identified by that edit. The independent
gateway blocks **after** committing a decision, so the worker cannot infer the
outcome from an interrupted call. Restart changes the preferred provider. All
calls for the old move still have to reach the original provider.

| Held response | Repeated POST | Fresh provider actions, in order | Terminal state |
| --- | --- | --- | --- |
| Reserve confirmed | 202 twice | reserve, undo | Cancelled |
| Reserve refused | 202 twice | reserve | Cancelled |
| Reserve confirmed, then undo interrupted | 202 twice, 202 during undo | reserve, undo | Cancelled |
| Original released | 409 twice | reserve, release | Transferred |
| Ordinary undo after refused release | 409 twice | reserve, release, undo | Compensated |

The grader checks the provider's actual holds and ticket after every POST.
It also checks permission before lookup, a stale event, a competing assignment,
an idempotent repeat, redacted progress, terminal retries and a quiet restart.
A completed cancellation leaves the original reservation and an open order.
Each [recorded grade](results.json) includes five C6 races followed by the
nine C5 transfers, 19 C3 previews and seven C4 delivery timelines on independent
restores. The evidence uses the C4 field name `cases` for the runner's `delivery`.

## Implementation

| Reference | How the cancellation wins | How the lost outcome is settled | Application diff |
| --- | --- | --- | ---: |
| [Conventional C#](conventional.patch) | Conditional update of the latest transfer from Reserving to Cancelling | Repeat the original key. Advance only if status and ticket still match. An empty ticket distinguishes reserve from undo. | +40 / −4 |
| [Alchemy](alchemy.patch) | The aggregate accepts Withdraw for the matching event and emits Progressed. | The policy repeats the same operation. Advance checks the phase. Undoing is internal and reads as Cancelling. | +33 / −7 |
| [Cohesive](cohesive.patch) | The subscription monitor checks the event and the native Process runtime rechecks the exact wait under the worker lease. | Recover the existing disposition by key. The cancellation scope unwinds confirmed receipts. Finish closes withdrawal before release and keeps the refusal path. | +29 / −8 |

Over the five new races each reference committed ten provider operations.
Conventional C# and Alchemy each sent 21 POSTs, including eleven duplicates
that the gateway deduplicated. Cohesive sent ten POSTs and sixteen lookups.
Recovery saved duplicate POSTs but made five more HTTP calls overall. These
are observed attempts under the injected holds, without a latency claim.

Git numstat counts application patch lines, including the two fixture clock
edits. The separate SDK change adds 140 and removes 20 production lines,
excluding tests and documentation. These are hand-built examples. No model
sessions or token measurements were involved.

```csharp
var scope = process.Scope("transfer", stock.Requests.Bindings, "Intervention")
    .CompensateOnFailure().CompensateOnCancellation("Cancelled");
var ticket = await scope.Effect(stock.Reserve, move, compensate: stock.Undo,
    onRefused: "Declined", id: new("reserve"));
await scope.Finish(stock.Release, ticket, onRefused: "Compensated", id: new("release"));
return "Transferred";
```

The application still authorizes the caller, identifies the cancellable request,
maps outcomes to HTTP, and blocks competing edits. Use the conditional monitor
entry point. The general Process cancellation API does not enforce this business
window. A worker race without a confirmed decision can return 503 for a retry.

The initial Cohesive run returned 503 twice on the confirmed case. The fixture
registered its frozen coverage clock globally while the subscription worker
used physical time. Using physical time at the endpoint passed the same probe.
The final application keys the clock to coverage reporting so the endpoint
can pass the ordinary request context. The grading schedule is unchanged.

## Limits and reproduction

The experiment starts with an admitted, visible transfer. It does not cover
a second assignment between commit and asynchronous admission, a new move
after cancellation or a live upgrade of an in-flight revision 1 Process. The
Cohesive reference reads the current transfer before the assignment transaction.
This is not an atomic admission guard across both stores. Revision 2 runs on
the original C3 databases with no prior transfer instances. No old C5 grade,
contract or package pin changes.

Use the matching C3 restore directory for each arm and the corresponding
qualified C5 directory containing `reference`. Cohesive starts at the
[compact bindings](../bindings/README.md) and uses the C3 publication dumps.
The feed needs all packages and the dependency manifest for
`0.1.0-eval.693bd2aa`. Each output directory must be new.

```sh
python3.11 qualify_c6.py conventional "$c3_conventional" "$c5_conventional" "$out/csharp"
python3.11 qualify_c6.py alchemy "$c3_alchemy" "$c5_alchemy" "$out/alchemy"
python3.11 qualify_c6.py cohesive "$c3_publication" "$c5_bindings" "$out/cohesive" --feed "$feed"
python3.11 -m unittest test_withdrawal test_withdrawal_evidence
```

Use `--baseline` to challenge the unchanged C5 application. A run with
`--only` is recorded as diagnostic even if the requested checks pass.

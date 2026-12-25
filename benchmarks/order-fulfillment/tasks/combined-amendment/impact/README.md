# C3 · Preview reservation routing and warehouse-change recipients

[Contract](task.md) · [Independent answers](impact_checks.py) · [Runner](qualify_c3.py) · [Evidence](results.json) · [Offline SDK replay](replay/README.md) · [Single assignment replay](assignment/README.md) · [Durable change replay](publication/README.md)

The three references passed on their own [C2](../preview/README.md)
applications and databases. Freeze `e2435cff3` predates all three patches.
No provider, subscription or reservation application was spliced into this
path. The host now takes trusted `AMENDMENT_POLICY` JSON at startup. C3
predicts initial eligibility and authorized audience at review time. It
does not run quotes, fallback, quotas, admission or webhook transport.

[C4](delivery/README.md) follows the preview with committed assignments and customer delivery on all three references.

## Observed answers

The current order has **one** outstanding unit. It entered with two.
Its revision 7 request for east was blocked while central was protected.
The current warehouse at revision 9 is west. The separate revision 10
fork starts in east and has a second blocked proposal, this time for central.

| Review | Policy | Provider | Recipients | Why |
|---|---|---|---|---|
| West to east | Base | harbor | all, leaving, zone | Preferred delta lacks cold handling |
| West to east | Preferred | delta | all, leaving | Delta qualifies and zone now watches central |
| West to east | Split | none | none | No single permitted provider covers both services |
| West to east | Quiet | harbor | none | Only disabled or unauthorized subscriptions remain |
| East to east | Base and preferred | none | none | A change of operator alone has no downstream effect |
| East to central | Base | harbor | all, transfer | Ridge lacks a seal and delta is outside the route |
| East to central | Preferred | harbor | all, transfer, zone | Even a capable preference cannot bypass the warehouse allowlist |

Each reference passed 19 scheduled forecasts, including base-policy
restarts, and 19 repeats with forged hints. These are repeated checks on
five order/decision/operator cases. The grader checks the exact authorized
response, both origins, credentials, other fields, balances, source positions,
and the unchanged C2 endpoint. An independent literal table defines
the candidates, missing services, chosen provider and recipients.

All five planted faults produced the intended behavioral failures.
Ignoring preference sent the forecast to harbor, bypassing a grant exposed
a different partner, and skipping the move check predicted work for an
unchanged order. The database witness detected a same-value UPDATE. The
downstream witness caught four failed availability probes even though
the response still matched.

Each C3 binary also passed [the inherited regression](check_inherited.py).
It reruns the five-page upgrade on that arm's earlier handoff and executes
each C2 assignment on a separate disposable restore. All 15 assignments
matched their forecasts. Only those assignments execute. The downstream
decisions are checked against the frozen table, without claiming actual
provider acceptance or successful webhook delivery.

## What changed

| Application | Added / removed | Existing behavior reused | New work |
|---|---:|---|---|
| [Conventional C#](conventional.patch) | 57 / 5 | Assignment projection and parameterized query | Join outstanding balance and apply eligibility and subscription rules in LINQ |
| [Cohesive](cohesive.patch) | 134 / 4 | Offline assignment, repositories and C2 explanation | Bind the SDK provider selector, declare a proposed move event and run typed subscriptions offline |
| [Alchemy](alchemy.patch) | 45 / 4 | Native aggregate state and `Intake.predict` | Parse policy with Zod and apply a pure planner to the predicted order |

Counts are `git apply --numstat` on application patches including host and
authentication changes. They exclude package updates and grader code.
No author or performance trial ran.

Cohesive's existing `Choose` supplies both the selected destination and
the unmet capabilities for every permitted account. A separate offline
command on the intake entity compares the current assignment with C2's
predicted state and emits a proposed change. It does not modify the
live assignment process. The app narrows enabled subscriptions using
typed partner, origin and destination filters. It passes the proposed
event through each subscription's `TryRead`.

Almost all of the added-line gap with conventional C# is in `Impact.cs`
(116 versus 39 lines). The preview has to bind an HTTP request contract
to obtain a provider selector, embed configuration values as expression
constants, and construct an interaction envelope with the correct
terminal node and local placeholder IDs to run the filters. A transport-free
selector, typed equality with a bound value, and matching directly against
an offline emission would simplify this example.

The first Cohesive attempt failed at startup on captured configuration
getters. Replacing them with explicit constants exposed a 500 from using
a placeholder terminal node. An intermediate build failed on a nullable
node ID. The qualified patch uses the actual returned outcome. These
development failures are separate from the five deliberate controls.

## Evidence boundary

The runner restores each sealed C2 database once and changes configuration
across starts. It uses the same physical-row, sequence and application-state
witness as C2, excluding Alchemy cluster bookkeeping. It counts upstream
calls beyond normal startup and checks a reachable downstream HTTP sink
with a positive canary. No additional traffic or committed application
writes were observed. These checks do not establish concurrent snapshot
isolation or detect rolled-back SQL statements. Continue from each arm's
`r9.dump`. The revision 10 archive remains a disposable test branch.

The recorded evidence stores identical downstream responses once under
`plans`. Each case references that plan and the matching C2 forecast.
[Evidence tests](test_c3_evidence.py) reassemble and check every response,
application lineage, inherited results and control observations.

## Reproduction

Use Python 3.11, Docker and the same offline images as C2. Set `first` to
the directory of C1 handoffs and `second` to the directory of C2 grades,
each with one directory per arm. For regenerated order IDs, copy the
`keys` object from the corresponding C1 handoff into the C2 directory as
`keys.json`. The grader verifies the C2 source and each archive against
its parent grade. Cohesive advances from the I8 pin to the existing
[W10 feed](../../webhook-publication/rebuild/README.md) at
`0.1.0-eval.69646b81`. Use the exact dependency manifest. Only the
disposable copy is relocked.

```sh
python3.11 -m unittest discover -s .
for arm in conventional cohesive alchemy; do
    set --
    if [ "$arm" = cohesive ]; then set -- --feed "$reader_feed"; fi
    python3.11 qualify_c3.py "$arm" "$second/$arm" "$out/$arm" "$@"
    python3.11 check_inherited.py "$first/$arm" "$second/$arm" "$out/$arm"
done
```

Run each control separately with a fresh output path and require the
specific behavioral failure recorded in the evidence. Compilation and
setup failures are inconclusive.

```sh
python3.11 qualify_c3.py conventional "$second/conventional" "$out/owner" --control owner
python3.11 qualify_c3.py conventional "$second/conventional" "$out/write" --control write
python3.11 qualify_c3.py alchemy "$second/alchemy" "$out/leak" --control leak
python3.11 qualify_c3.py cohesive "$second/cohesive" "$out/preference" --feed "$reader_feed" --control preference
python3.11 qualify_c3.py cohesive "$second/cohesive" "$out/probe" --feed "$reader_feed" --control probe
```

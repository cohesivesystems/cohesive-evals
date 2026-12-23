# C5 · Move an existing reservation

[Contract](task.md) · [Independent checks](transfer_checks.py) · [Gateway](gateway.py) · [Evidence](results.json)

The change starts from the [three C4 references](../policy/README.md).
An operator can assign a different warehouse. The assignment commits first.
Customer notification and stock transfer independently observe that move.
A quiet audience still requires a transfer.

## Reservation results

All three references passed nine independent stock timelines,
19 inherited previews including their forged-hint variants, and seven
customer delivery scenarios per application. The three live controls
failed their intended checks. The three
lost replies occurred after the provider applied the action. Only reserve
was outstanding in the first case, release in the second, and undo after
a refused release in the third. The original provider remained harbor when
the replacement host preferred delta.

| Across the nine C5 timelines | Conventional C# | Alchemy | Cohesive |
| --- | ---: | ---: | ---: |
| Distinct provider decisions, including refusals | 12 | 12 | 12 |
| POST attempts | 15 | 15 | 12 |
| Receipt lookups | 0 | 0 | 15 |
| Lookups that recovered an existing receipt | 0 | 0 | 3 |

Conventional and Alchemy resubmitted the same key. Cohesive looked up the
outcome on every attempt. Avoiding three repeated POSTs cost 15 lookups
in this schedule. Counts exclude the independent inherited webhook runs.

## Implementation comparison

| Responsibility | [Conventional C#](conventional.patch) | [Alchemy](alchemy.patch) | [Cohesive](cohesive.patch) |
| --- | --- | --- | --- |
| Record the obligation | Insert a transfer and enqueue customer messages inside the assignment transaction, sharing a GUID | Include the selected provider and quantity in the aggregate's assigned event. Evolve pending stock and customer state together | Reuse C4's typed warehouse-change event. A live subscription starts an atomic admission Process with the emission ID and retained routing settings |
| Decide the next operation | Switch on the phase and response, then compare and update the pending phase | The Transfer policy calls Stock and submits Advance. The aggregate accepts the matching event and phase and evolves Progressed | Three guarded receipt transitions determine eligibility for the next request. DeliverFrom records receipts and schedules outstanding requests |
| Restart after a missing reply | Scan durable pending rows and repeat the same POST | Resume pending aggregate state and repeat the same POST | Recover the event cursor and admission independently. Look up the provider disposition by key before a possible POST |
| Application patch (+/−) | 117 / 5 across 6 files | 80 / 12 across 4 files | 175 / 3 across 8 files |

Counts use Git numstat on each application patch against its own C4 parent.
They include whitespace changes and exclude the SDK, package repinning,
checks and evidence. These are hand-built references. There are no author
sessions, token measurements or timing comparisons here.

## What the SDK adds

The starting SDK at `766bfb77` could read durable events, run typed webhook
policies and execute atomic Processes. Its machine reaction host watches
state-machine movements. The move in C4 is a field change. The new binding
uses the existing committed publication and policy cursor for a Process
consumer, independently of the customer subscription.

```csharp
var reaction = AssignmentChange.Subscribe("move-transfer").Start(AdmitTransfer, planner.TransferRoutes(),
    static (id, fact, routes) => new Activation(fact.OrderId, id.Value, fact.From, fact.To,
        routes.Single(r => r.Partner == fact.Partner && r.Destination == fact.To).Provider,
        id.Value + "-reserve", id.Value + "-release", id.Value + "-undo"));
```

The subscription starts at the live head. The PostgreSQL binding retains
the non-secret provider choices by commit interval. The projection must
remain deterministic. A direct SDK test defers admission, replaces the
host, and verifies the original event uses the old settings while a new
event uses the replacement settings. The benchmark instead loses provider
replies **after** admission.

The source commit, atomic admission and cursor acknowledgement are separate.
Admission accepts a repeated emission ID, defers a different pending move
before writing and initializes a new transfer after a terminal state.
Only a true result acknowledges admission. The worker receives its own
partition grant. The initiating console credentials do not travel with it.
The SDK's entity delivery worker executes the external steps outside the
transaction. The application still defines the admission record, typed
request shapes, keys, transitions, refusal semantics and authorized status
projection. The second SDK change adds `schema.Delivery(domain.Transfers)`
to create and validate the worker columns on reopen.

## Boundaries

* The stock simulator starts with one unit at the original site. An explicit
  release refusal requires undo with the actual replacement ticket.
  An unavailable provider leaves work pending. A reserve refusal or successful
  undo preserves original stock and leaves the warehouse edit committed.
* The two C3 archives are independently restored for each schedule. Only
  the application is killed within a recovery scenario. There is one active
  host and one unsettled move per order. Neither cancellation nor competing
  quantity changes are exercised. Cohesive reads remaining quantity on
  admission. The other two references retain it with the assignment.
* The transfer checks compare move identity to the customer requests when
  there are recipients. For a quiet audience, the first reserve key supplies
  the identity. The gateway deduplicates identical retries. No exactly-once
  network guarantee follows from a single stock change.
* These runs start the new code on the archived pre-move data. They do
  not test an in-place upgrade of pending C4 events. The latest status is
  visible to console users only. Provider tickets stay out of this endpoint.

## Development evidence

The contract, gateway and independent expectations were committed in
`b189018e2`. The gateway accepted chunked bodies in `84a8a3fff` before
any application patch. Initial runs found the following problems.

* Anonymous conventional requests returned 403 before the new route joined
  the identity middleware. Both C# applications register the route.
* The first runner opened two HTTP witnesses on port 8587 during inherited
  previews. The corrected runner keeps C3's own customer witness and
  observes the reservation gateway separately.
* A nullable projection initially failed the Cohesive build. Registration
  then rejected using the future ticket as its own request input. Reserve
  now has a distinct request type with an empty reference.
* On SDK `1e21887e` a manual migration added delivery columns, but strict
  schema validation rejected them on restart. The final SDK includes the
  delivery column declaration and a live test for a missing retry default.
  The first shared worker change also broke four log-sensitive webhook
  tests. Preserving the webhook label fixed the regression.
* The SDK suite on two disposable PostgreSQL 17 instances passed 932 tests
  with the database owner profile enabled. Ten Cosmos-dependent tests were
  skipped. The SDK delta from `766bfb77` adds 206 C# implementation lines
  and removes 15, with 137 added test lines, counted separately.

## Reproduce

Use Python 3.11 and the same Docker prerequisites as [C4](../README.md).
Supply the C3 run roots containing the original archive pair and the C4
run roots containing the sealed source. Use the publication replay for
Cohesive's C3 parent and the policy replay for C4. Use the extracted
`0.1.0-eval.2a7a2209` feed with its dependency manifest. All output paths
must be new.

```sh
python3.11 qualify_c5.py conventional "$c3_conventional" "$c4_conventional" "$out/conventional"
python3.11 qualify_c5.py alchemy "$c3_alchemy" "$c4_alchemy" "$out/alchemy"
python3.11 qualify_c5.py cohesive "$c3_publication" "$c4_policy" "$out/cohesive" --feed "$feed"
python3.11 probe_transfer.py "$c3_conventional" "$c4_conventional" "$out/controls"
python3.11 -m unittest test_c5_ledger test_c5_evidence
```

The runner verifies the source and archive digests, compiles once per arm
and retains per-schedule progress. A subset selected with `--only` is a
diagnostic. The offline tests read the checked-in evidence. The three live
[controls](controls/) change the provider, invent a release ticket and
abandon compensation in separate conventional copies. Only the intended
named ledger failures count as detections.

## Follow-up

[Durable Process replay](durable/README.md) compares native receipt-driven compensation with this original reference and Alchemy.

[Compact binding replay](bindings/README.md) shares gateway declarations and binds the order lookup from the subscription. It also tests replacing the application while each provider reply is outstanding.

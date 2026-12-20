# Load Lifecycle

**References qualified locally · no author sessions or SDK changes.** Can an author add
partial delivery without releasing a vehicle early, counting a receipt twice
or publishing a stale load? See the [program plan](../EVALUATION-PLAN.md),
[business contract](contract.md) and [obligations](obligations.md).

A dispatcher books equipment for a time window. A consignee may accept only
part of a shipment, with the remainder still on the vehicle. The driver can
lose connectivity after submitting a receipt. The next dispatcher uses Load
Search to decide whether the equipment is free. This is a designed scenario
awaiting domain review. It does not estimate production incident frequencies.

## First qualification

All four references passed twice on fresh databases at both stages.
The common evaluator caught all ten targeted C# mutations at the expected
operation and field in both runs. See [the method and implementation
boundaries](QUALIFICATION.md) and [the retained evidence](qualification.json).

The clearest shared responsibility is handling command identity across
loads, including rejected decisions. All four implementations explicitly
record it. Whether existing framework hosts can take that over while
preserving cross-load conflicts is a follow-up question.

## Sequence

Each row adds behavior to a passing predecessor. Only the first two rows have
a proposed [scoring graph](graph-v1.json). Later rows are design candidates.

| Stage | Change | Interaction to preserve |
|---|---|---|
| 1 | Create, reserve, dispatch and complete whole loads | Competing reservations, current eligibility, retry and search recovery |
| 2 | Accept partial receipts | Quantity conservation, vehicle release and one publication per accepted change |
| 3 | Substitute equipment in transit | Preserve delivered units and the old assignment interval |
| 4 | Cancel undelivered units and reopen | Preserve receipts and reacquire capacity before resuming |
| 5 | Split the remainder across vehicles | Conserve quantity across parent and children without double booking |
| 6 | Correct an earlier assignment | Update old and new owners and historical read models |
| 7 | Settle and reverse completed work | One economic effect per accepted settlement or reversal |
| 8 | Exercise concurrent writers and interrupted recovery | Preserve committed effects and agreement across projections |

Add a separate, capability-independent task from the same stage 1 starter
to decode a carrier manifest. Keep this branch outside the cumulative chain.
Treat dispatch guards as provisionally aligned and the cross-load release and
retry problem as adjacent. Verify classifications at the selected SDK pins.
Reserve a different domain's partial-acceptance request for transfer.

## Comparison design

Start with four independently qualified stage 1 implementations. Give each
author the same stage 2 task, its own stack's reviewed starter and identical
access to local verification. Each arm owns its persistence, decisions,
coordination and read-model maintenance.

| Arm | Intended implementation |
|---|---|
| Conventional C# | Idiomatic .NET application with PostgreSQL transactions |
| Cohesive C# | Native entity transitions, domain events and relations where applicable |
| Conventional TypeScript | Idiomatic Node application with PostgreSQL transactions |
| Alchemy Domain | Use @alchemy.run/domain for aggregate decisions, event evolution and command identity. Expose any handwritten coordination and projection repair |

Share transport, offline dependencies, database provisioning and evaluation
tools within each language where practical. No shared business reducer,
idempotency store or publication worker. Start with one application host
and a disposable PostgreSQL database per attempt. Give each process a fresh
memory image on restart. Do not import the warehouse external-writer bridge.
The TypeScript starting candidates from warehouse are Node 24, Domain and
Effect Cluster 2.0.0-beta.88 and Effect 4.2.1. Verify compatibility at
qualification before locking versions. Check how much work lives in Effect
before interpreting the Alchemy contrast.

For the first calibration propose four matched blocks of four authors, one
fresh session per stack per block, balanced so each stack runs once in each
position. Use one model, 60,000 charged tokens and 45 minutes per session.
Retain a draft at the first explicit verification checkpoint and a sealed final.
Mark missing drafts explicitly. The independent grader never feeds authors
diagnostics. This is one reviewed starter lineage per stack with repeated
trials. Use counts for calibration. Confirm on independently written starters
and cumulative handoffs before generalizing. Run comprehension separately
with prediction questions about reservation release, duplicate receipts
and the search result after restart.

## Readiness

1. Review the domain assumptions, examples and obligation boundaries. Lock
   the public contract separately from the hidden schedules and answers.
2. Build the trusted history evaluator and qualify it against hand-calculated
   traces. Reuse the [fulfillment oracle boundary](../order-fulfillment/domain/oracle-v1.md).
   Never feed the candidate's response into future expectations.
3. Implement stage 1 starters and stage 2 references. Run all positive,
   negative, restart and isolation checks twice on fresh databases in each
   stack. Run the [defect controls](obligations.md#qualification) before freezing.
4. Record the SDK and package pins, model settings, hashes, test access and
   failure rules in a run manifest. Start calibration only with authorization
   for these new private packets. No earlier Load Search approvals apply.

Start with the minimal Load Search projection in the contract. Connecting
the existing twelve-input view is a separate integration test after these
semantics are stable. Existing Load Search scores remain independent.

## Initial responsibility inventory

Use the same rows for each implementation and attach the decision site or
inspection evidence. Leave ownership unknown until qualification.

| Responsibility | Evidence to inspect | Question for the SDK |
|---|---|---|
| Decide partial acceptance | Receipt bounds and resulting quantity | Can a declared transition enforce conservation? |
| Populate business history | Accepted revision and increment after Complete | Can evolution reconstruct the decision without duplicate arithmetic? |
| Coordinate reservations | Rejected competing booking and successful later release | Where is exclusion enforced across load IDs? |
| Recognize a retry | Original response after later work and restart | Is command identity scoped across aggregates? |
| Maintain search | Revision and field changes after a partial receipt | Can projection and invalidation follow from the declaration? |
| Recover publication | Visibility after lost reply and cold restart | Which repair steps must the application supply? |
| Decode carrier data | Malformed manifest with a precise location | What framework cost remains outside the core domain? |

Keep business policy explicit. For example, the application owns the choice
to release only after full delivery. Whether the change to the reservation
and search row follows automatically is an empirical question.

# I2 · Periodic partner updates

[I1 starting point](../partner-orders/README.md) · [Product request](task.md) · [SDK audit](SDK-AUDIT.md) · [Feed](feed.py) · [Checks](update_checks.py)

A partner submits two units. A later feed requests three. The operator should
see revision 2 on the same order. Retrying the original push must still return
the revision 1 receipt, even though no stock remains.

## Fixed schedule

Use a fresh copy of each [I1 reference](https://github.com/cohesivesystems/cohesive-evals/pull/493)
on its carried A2 database. Count orders and reservations before the pushes.
Submit `ext-17` at revision 1 for two units of `sample-stock` from A, then B.
Retain both local IDs, A's receipt and the initial activity. Leave both orders
Submitted. Start the updated application on the same database with only A's
feed enabled. The existing I1 retry test that packs an order runs separately.

| Boundary | Input | A / ext-17 revision, units | Added orders and reservations | Stock |
|---|---|---|---|---|
| Existing | Two original pushes | 1, 2 | 2 each | 7 → 5 → 3 |
| Overlap | A17, A18 then A18, A19, all with the same timestamp | 1, 2 | 4 each | 3 → 2 → 1 |
| Increase | Repeat A19, then A17 requests three units | 2, 3 | 4 each | 1 → 0 |
| Stale | Repeat A17 revision 2, then revision 1 with a later timestamp | 2, 3 | 4 each | 0 |
| Decrease | A17 requests one unit | 3, 1 | 4 each | 0 → 2 |

A18 and A19 each reserve one unit. B17 always reserves two. Every identity,
opening, quantity edit, reservation, stock balance and attributed change is
checked at each boundary. Only local IDs and action IDs are learned from
the applications. Expected business values are fixed independently of feed
generation. Replaying the original push after each amendment must return the
original receipt. Changing its quantity to three must still conflict.

## Fixture and assertions

- Use the existing disconnected [provider host](../driver/reservation_partner.py)
  with `feed.py` on port 8585. Configure a 250 ms poll interval. Keep the
  script, controls, expected values and log outside the application container.
- Capture `observe(..., OPENING, {}, [])` before starting the new host. Pass
  that result to `check_updates`. Its driver callback waits for two empty
  responses at cursor index 2, then releases one batch per call by touching
  `/tmp/open-2`, `/tmp/open-3` and `/tmp/open-4` inside the provider. Return
  the complete private `/tmp/requests.jsonl` trace after two empty responses
  at each next index. Never trigger application polling from the grader.
- Allow 15 seconds per boundary in the live runner. Distinguish a missing
  provider, failed startup or broken observation channel from a healthy
  application missing a page. Exercise the HTTP trace and destination checks
  independently. A cursor alone never establishes an applied amendment.
- Observe row versions only on the three inherited business tables across
  stale input and push retries. Cursor and polling metadata may change.
  Keep acquisition progress distinct from partner revision and local order ID.

## Grader qualification

Run from the repository root with Python 3.11.

```sh
PYTHONPATH="$PWD" python3.11 -m unittest discover -s benchmarks/order-fulfillment/tasks/partner-updates
```

The tests follow encoded cursors over HTTP and exercise synthetic operator
responses. Negative examples include a skipped page, stopped polling, rewind,
stale revision, replacement ID, wrong partner balance, stale reservation,
broken attribution, missing activity, rewritten opening and hidden extra order.

In separate local probes both **unchanged I1** applications passed the opening,
original push retry and conflict checks. With no additional orders the overlap
check failed at `overlap/effects`. Two supplemental pushes produced the expected
four-order state. A same-value stock update changed the row-version digest
on both layouts. Those pushes only exercised the observer.

## Implementations

Both references use the same partner feed and polling interval.
The host supplies the partner, polls every 250 ms and follows the opaque
cursor after every record on the page has committed. An idle page repeats
its token. Each record commits separately and progress lives in memory.
Crash recovery for the feed, backfill and invalid input are outside I2.

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Poll and publish | [Application worker](conventional/PartnerFeed.cs) runs a timer, reads each [page](conventional/PartnerSource.cs) and calls the writer | [Host registration](cohesive/PartnerFeed.cs) binds the response, records, next cursor and typed command outcomes to the SDK |
| Track progress | Assign the next cursor after the loop | Advance an in-memory ledger after publication. An unchanged empty page leaves the checkpoint alone |
| Amend a submitted order | [Lock and update](conventional/updates.patch) the origin, order, reservation and stock in one Npgsql transaction | [Atomic Process](cohesive/updates.patch) preserves machine state, reserves or releases the difference, resizes the reservation and advances the origin |
| Replay the original push | Retain the receipt and add a current revision column | Keep the original identity and submitted quantity while advancing the accepted revision |

In the [first I2 implementation](https://github.com/cohesivesystems/cohesive-evals/tree/328be435e/benchmarks/order-fulfillment/tasks/partner-updates),
both applications owned the same polling loop. [Cohesive #1189](https://github.com/cohesivesystems/cohesive/pull/1189)
executes the declared ingestion Process. [Cohesive #1193](https://github.com/cohesivesystems/cohesive/pull/1193)
replaces the [earlier application callback](https://github.com/cohesivesystems/cohesive-evals/blob/0ce848c2f450eccc9a9092725e6b4bba823117bd/benchmarks/order-fulfillment/tasks/partner-updates/cohesive/updates.patch)
with two declarations.

- `PartnerOrders.Import` binds the same prepared order Process as the push
  route. The worker has a synthetic local service grant for `fulfillment.write`.
  The configured partner supplies both the audit actor and the order key's
  partner component. The SDK checks the grant and creates a fresh change ID
  per attempt. The application still owns identity encoding and business rules.
- `PartnerFeed` accepts `Accepted` and `Replay` and rejects `Conflict`. The SDK
  also stops on strict transition rejection. The compiled ingestion definition
  records the target Process reference and the outcome mapping.

Publication stays ordered. A failed page can leave earlier records committed.
Local settlement sends no acknowledgement to the provider. Neither application
persists cursor progress across a process restart.

## Live qualification

The [runner](qualify_updates.py) verifies the I1 source and snapshot hashes,
starts the old host to accept both orders, then restores that database for
each upgraded build. It checks both the private provider trace and the public
warehouse behavior. A build failure, a dead host or a different failing
assertion gives a planted defect no credit.

| Reference | Feed boundaries | Planted faults detected | Retained checks |
|---|---:|---:|---|
| [Conventional](conventional-results.json) | 4/4 | 6/6 | I1, A2, A1 and cancellation |
| [Cohesive](cohesive-results.json) | 4/4 | 6/6 | I1, A2, A1 and cancellation |

Each condition caught a dropped page tail, wrong partner, stale overwrite,
stale origin, unchanged reservation and missing stock credit. Separate clean
restores with polling off exercise I1 commit abort, lost reply and restart,
12 attribution checkpoints, 15 history checkpoints and five cancellation
schedules. The stale control promotes the older revision after the
newer one at the feed boundary. The conventional fault tracks the highest
revision across calls. The Cohesive fault tracks it within the ordered page,
which contains both revisions. The wrong-partner control switches the
configured source in Cohesive and the writer argument in conventional.
The dropped-tail fault truncates each application's record selection.
The assertion names and expected observations are unchanged.
These are reference checks. No author sessions or scores.

## Reproduce

First [build and qualify both I1 references](../partner-orders/README.md#reproduce).
Keep the same shell, repository root, scratch directory and private A2 outputs.

```sh
gh release download eval-sdk-8de38400 --repo cohesivesystems/cohesive --dir "$scratch/update-sdk"
python3.11 "$tasks/partner-updates/qualify_updates.py" \
    "$scratch/intake-conventional" "$scratch/conventional" "$scratch/update-conventional"
python3.11 "$tasks/partner-updates/qualify_updates.py" \
    "$scratch/intake-cohesive" "$scratch/postgres" "$scratch/update-cohesive" --sdk "$scratch/update-sdk"
```

Each run needs a fresh output directory. The runner writes results.json
there. Database dumps and hashes that include them vary across runs.

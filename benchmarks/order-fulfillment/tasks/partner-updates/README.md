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

## Evidence so far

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

The live I2 driver, passing references and deliberately broken applications
remain to be qualified. Run the full I1 checks separately with polling disabled.
No I2 author runs or comparative scores.

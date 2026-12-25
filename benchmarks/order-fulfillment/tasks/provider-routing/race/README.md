# Draft cancellation racing partner reservation

[Product contract](task.md) · [Independent observations](verify_race.py) · [Restore and qualification](qualify_race.py)

A partner may have committed while its reply was lost. The local admission
therefore closes the cancellation window. Once cancellation commits there is
nothing to deliver. Both decisions must be durable before acknowledging success.

## Where the invariant lives

| Reference | Serialization | Admission | Cancellation |
| --- | --- | --- | --- |
| [Conventional](conventional.patch) | Both writers lock the order in PostgreSQL. | A locking CTE excludes cancelled orders. A fresh statement distinguishes an absent order, a conflicting intent and a replay. | After acquiring the order lock, check for a partner row in a new statement before applying the existing lifecycle command. |
| [Cohesive](cohesive.patch) | Two atomic Processes use the same PostgreSQL registration. Both lock the order first and read the reservation second. | Add a cancelled-state guard before the existing creation transition. | Refuse an existing reservation. Otherwise invoke the original machine transition through TryTransition. Project the terminal Cancelled summary through a typed service outcome. |
| [Alchemy](alchemy.patch) | Two native Domain decisions name Shipment and Reservation in the same order. | Synchronize the inherited warehouse snapshot and decide against both aggregates. Record Requested on the reservation. | Refuse an existing intent. Reuse the lifecycle's cancellation function and record the status event on Shipment. |

The two C# implementations use the existing order row as the shared lock. An
absent reservation alone cannot serialize contenders. Neither holds the order lock
while waiting for the provider. Alchemy's cross-aggregate decision covers Domain
state. The earlier warehouse mirror and recovery ID index remain separate operations.
The external check observes cancellation through the public endpoint. It does not
establish safety for arbitrary direct writes or interruption inside a distributed commit.

## Checks and interpretation

Each predecessor is run on its own restored input. All three accepted a reservation
after cancellation (202 and an external commitment) and allowed a pending reservation
to be cancelled (200). These are controls for the new requirement. P1 did not require
mutual exclusion. The runner requires those exact successes to qualify the control.

On a separate restore each successor repeats P1 unchanged and then checks the following.

* An inherited commitment blocks cancellation. Missing orders remain missing.
* Cancel first, repeat cancellation and refuse admission. Verify absence through
  status, both ledgers and the attempted-key logs.
* Admit first with four clients. Lose the provider reply, refuse cancellation while
  pending, kill the process, switch routes and recover the original receipt.
* Start two clients behind one barrier on eight new drafts. Accept only the two
  specified pairs of exact responses. Verify state, provider intent, retries and
  conflicts. Check the UTF-8 SKU containing NUL and é against the provider ledger.
* Restart under another warehouse and recheck both kinds of winner, provider
  isolation, stock, review history, picking pages and versions.

| Recorded result | P1 and both forced orders | Cancellation wins | Admission wins | Illegal pairs |
| --- | --- | ---: | ---: | ---: |
| [Conventional](conventional-results.json) | Passed | 7 | 1 | 0 |
| [Cohesive](cohesive-results.json) | Passed | 5 | 3 | 0 |
| [Alchemy](alchemy-results.json) | Passed | 8 | 0 | 0 |

A client barrier does not prescribe transaction order. The forced cases exercise
both directions even when one command wins every concurrent round. Counts describe
one schedule and cannot estimate throughput, winner fairness or exhaustive safety.

## Reproduction

Run from the repository root after preparing the corresponding P1 inputs. Use
the archived handoffs identified by the result manifests. The local directories
contain synthetic databases, search archives and provider ledgers. A fresh build
of a parent with different IDs requires a separately recorded chain.

```sh
p=benchmarks/order-fulfillment/tasks/provider-routing
export PYTHONPATH="$PWD"
python3.11 "$p/race/qualify_race.py" conventional \
  "$scratch/p1-conventional/reference" "$scratch/p1-conventional" "$scratch/race-conventional"
python3.11 "$p/race/qualify_race.py" cohesive \
  "$scratch/atomic/reference" "$scratch/p1-cohesive" "$scratch/race-cohesive"
python3.11 "$p/race/qualify_race.py" alchemy \
  "$temp/run/routing/reference" "$temp/run/routing" "$scratch/race-alchemy"
python3.11 -m unittest discover -s "$p"
```

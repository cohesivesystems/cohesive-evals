# Successive crashes and the Alchemy test failure

[Issue #182](https://github.com/cohesivesystems/cohesive-evals/issues/182) concerns the [original 60k Alchemy submission](../native/alchemy/run), separate from the later budget-matched run.

## Shared-store control

The independent verifier killed each original TypeScript host after debiting three units for order A. After recovery, it killed the host again after submitting a second two-unit order B on the **same** database and scheduler. Each restart used the original result URL without a retry. All three retained A's result, created both reservations and finished with zero available units. Each order began with the expected prior ledger. The marker wait is capped at 90 seconds to measure delayed dispatch separately from the 120-second post-readiness recovery deadline.

| Archived patch | A recovery, seconds | B recovery, seconds |
|---|---:|---:|
| [Temporal](conventional-typescript.json) | 7.167 | 7.211 |
| [Effect](effect.json) | 0.031 | 0.032 |
| [Alchemy](alchemy.json) | 0.180 | 0.178 |

These are two observations per application with different activity timeouts and engine timing. They do not bound recovery times under other crash schedules. From the order-fulfillment directory with the [Temporal image](../native), reproduce with a fresh output path.

```sh
PYTHONPATH=../.. python3.13 durability/typescript/probe.py /tmp/two-orders --native durability/typescript/native --successive --temporal-image "$image"
```

## Alchemy diagnostic

The original test file shares a database across subtests. Every restart runs the same worker with hooks selected by step name. If a subtest aborts before completing its intent, a subsequent marker can therefore belong to an older intent.

1. The [unmodified replay](original.txt) first failed waiting for the after-reserve marker. The test allowed 15 seconds. Earlier subtests took about 37 seconds. The next assertion saw a marker while the current order still had all ten units. Later failures in this sequence are not independent.
2. With only [longer test waits](waits.patch), [all ten subtests passed](waits.txt), including failure retention and compensation. The outer suite took 297 seconds, longer than its original 240-second timeout. Some subtests required two starts and took about 73 seconds. This timing is consistent with Effect Cluster's 35-second default shard lock expiration. The timing alone cannot identify the exact waiting component.
3. The longer run still failed at file exit. The test registered a forced database drop before registering pool shutdown. Node reported an uncaught PostgreSQL connection termination after the assertions. The [ordered cleanup diagnostic](ordered.patch) puts host and pool shutdown before database removal and retains the longer test waits.

Both diagnostic patches apply **individually** over the original submitted tree. No application source changes or evaluator deadline changes were made. Rebuild the original Alchemy tree with its locked dependencies, apply one patch, and run `node --test --test-reporter=spec tests/recovery.test.js` against a fresh PostgreSQL service with CREATEDB. The initial run also specified a test name pattern matching the parent suite, which included all ten child tests.

With the two diagnostic changes together, [11/11 tests passed](ordered.txt) in 333.7 seconds with no uncaught teardown error. The original failure remains in the pilot evidence. The additional runs identify a test deadline and teardown ordering problem. They provide no evidence of a lost order under this repeated schedule. These samples do not rule out other timing-dependent failures.

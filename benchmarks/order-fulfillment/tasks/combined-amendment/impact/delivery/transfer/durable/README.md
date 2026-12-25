# C5 · Durable Process replay

This replay applies [a second overlay](cohesive.patch) to the [original C5
Cohesive application](../cohesive.patch). It uses the local evaluation SDK
`0.1.0-eval.aeebe6dc`. The original patches, grades, fixtures, gateway,
[task](../task.md) and independent checks remain sealed. The comparison
uses the recorded [Alchemy reference](../alchemy.patch) without rerunning it.

## What moved

A live warehouse change starts a request Process. The subscription retains
the routing settings that covered the event. Its input projector selects the
provider and reads the order's remaining quantity at admission. A host that
finds an existing start uses its original input. The SDK indexes the latest
admission by subject and advances the source after semantic completion or
failure. A crash before the index write leaves the event eligible for retry.

The application declares three provider operations, the terminal response
rules, the request sequence and a redacted operator view. The native scope
registers undo only when reserve returns a ticket. Release and undo both
consume that ticket. A refusal of reserve leaves the original hold alone.
An explicit refusal of release runs undo. The scope returns the intervention
outcome if the correction itself refuses. That last path is outside C5.

The SDK handles checkpointing, lookup before submission, receipt
reconciliation, compensation order and recovery. The provider still must
deduplicate and retain dispositions for the entire recovery window. A
missing lookup must authoritatively exclude a committed operation. This
profile supports bounded sequential request Processes with a single use of
each operation on a path. It does not cover arbitrary Process hosts.

Alchemy includes quantity and provider in the assigned move. A policy sends
requests, the aggregate validates the event and phase and evolves progress,
and startup resumes pending transfers. The Cohesive quantity read occurs
later than Alchemy's. The contract covers one unsettled move per order.
A concurrent quantity change before admission needs a separate check.

## Measurement

| Reference | C4 to C5 application patch | Files | POSTs | Lookups | Distinct decisions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Alchemy | +80 / −12 | 4 | 15 | 0 | 12 |
| Original Cohesive | +175 / −3 | 8 | 12 | 15 | 12 |
| Native Process | +113 / −3 | 6 | 12 | 15 | 12 |

Application churn uses Git numstat on application sources compared with
each reference's own C4 parent, including whitespace. The second overlay
alone is +85 / −147 against the first Cohesive C5 implementation. The SDK
change adds 379 production lines and removes one, counted separately from
application code, tests, documentation, dependency changes and evidence.

Across the [nine transfer cases](results.json), the three held POSTs each
led to a successful lookup of the original disposition without another POST
on that key. Alchemy resubmitted each interrupted operation with its
original key. It made fewer total HTTP requests. Neither count measures
latency, authoring effort or an exactly-once transport guarantee.

## Reproduction

Start with the same qualified C3 publication root containing the r9 and r10
dumps and the original C5 Cohesive output directory containing its sealed
reference. Extract the evaluation feed including the manifest. From here run

```sh
python3.11 replay.py "$c3_publication" "$c5_cohesive" "$new_output" --feed "$feed"
python3.11 -m unittest test_replay
```

The live run restores clean databases for the nine transfer scenarios,
19 inherited previews and seven webhook timelines. Use a fresh output
directory. A subset requested with `--only` produces diagnostic evidence
only. The offline tests verify the recorded source and input seals, replay
the independent stock and customer assertions and check the held keys.

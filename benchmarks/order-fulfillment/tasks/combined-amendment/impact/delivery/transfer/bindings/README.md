# C5 · Shared gateway declarations and typed admission reads

This [application overlay](cohesive.patch) starts at the [durable Process
replay](../durable/README.md). Only the stock gateway, subscription projection
and an unused persistence accessor change. The transfer Process, public
operator view, provider protocol, [task](../task.md) and independent assertions
stay fixed.

## Binding responsibilities

The gateway supplies the provider client, lookup prefix, typed reply mapping,
refusal rule, evidence horizon and lease once. Each operation names its
accepted receipt. Its name supplies the default POST path and key suffix.
A refusal takes precedence over success. Other unexpected replies are errors,
so an ambiguous result cannot authorize release or compensation.

The subscription specifies the required order, the key derived from the
event and a synchronous projection. PostgreSQL uses the exact publication
registration and its partition. The SDK creates the operation context,
propagates cancellation and reads the row before initial admission. A missing
row leaves the event pending without contacting stock. The native Process
continues from its saved input after a restart, even when the row is missing.

Routing settings still belong to the publication interval. The order quantity
comes from admission time. It is neither an event-time snapshot nor an atomic
read with the Process start. The upgrade tests cover a committed start in
each of the three external waits. They do not address a concurrent second
move or changes to the meaning of the input selector.

## Comparison

| Reference | Application lines added / removed from C4 | Files | POSTs | Lookups |
| --- | ---: | ---: | ---: | ---: |
| Alchemy | 80 / 12 | 4 | 15 | 0 |
| Cohesive with receipt transitions | 175 / 3 | 8 | 12 | 15 |
| Cohesive with explicit Process bindings | 113 / 3 | 6 | 12 | 15 |
| Cohesive with shared bindings | 96 / 3 | 6 | 12 | 15 |

Git numstat includes whitespace and excludes packages, harness, evidence and
SDK. The immediate application change is +14 / −31 across two files.
SDK production code is +198 / −12, separate from tests and docs. Call counts
cover the nine standard stock cases only. The first three rows use archived
grades. These hand-built references do not measure author time or tokens.

## Reproduction

Use the same C3 publication directory with the original r9 and r10 dumps,
the previous durable Process grade directory, and the extracted SDK
`0.1.0-eval.0b98f6f0` feed including its dependency manifest. From here run

```sh
python3.11 qualify_bindings.py "$c3_publication" "$durable_c5" "$new_c5" --feed "$feed"
python3.11 check_upgrade.py "$c3_publication" "$durable_c5" "$new_c5" "$upgrade"
python3.11 -m unittest test_bindings
```

The first command runs nine stock transfers, 19 previews and seven customer
timelines with independent database restores. The second command builds both
applications in a disposable workspace. Each fresh timeline uses the old
binary for the interrupted call and the new binary for both recovery and
the quiet restart. The [recorded evidence](results.json) keeps this
additional exercise separate from the standard run. The offline tests
verify seals and check the independent ledger, pending and terminal states,
authorization-sensitive disclosure, retained ticket and customer deliveries.

The first upgrade grader returned a passing result before its outer zsh
wrapper tried to assign the read-only variable `status`. A second run used
a corrected wrapper and fresh fixtures. Both evidence sets are retained.
The wrapper is unnecessary when invoking the commands above directly.

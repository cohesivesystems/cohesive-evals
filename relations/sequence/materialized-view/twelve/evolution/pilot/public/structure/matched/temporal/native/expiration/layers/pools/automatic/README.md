# Stage 23 repeat · Automatic getter recognition

**All eight Cohesive drafts passed on the first attempt, up from five
in the original study. Conventional C# passed eight of eight in both.**
All [drafts and finals](results/results.json) passed 84 inherited and six
new checks and reopened with sources hidden. Neither stack had an
observed escaped defect. The [requirement](../requirement.md) combines
effective-dated equipment pool membership with per-load aggregation.

All eight Cohesive drafts used ordinary getter-only properties without
ShapeIgnore. The revised [guide section](computed.md) appeared in
[command output](guide.json) for all eight authors during drafting.
The unchanged-draft replay below isolates the SDK fix. The 32 fresh
GPT-6.2 Sol sessions measure the combined experience with the new guide
and SDK.

## Implementation effort

Each of four stage 22 applications per stack was extended twice. One
session could build during verification and one could also write and run
scratch checks. All eight executable sessions recorded a successful run.
No author revised the production draft during verification.

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Draft writing tokens | 109,751 | 86,100 |
| Verification tokens | 57,219 | 31,899 |
| Total implementation tokens | 166,970 | 117,999 |
| Median implementation tokens | 21,064.5 | 14,932 |
| Production lines added plus removed | 293 | 180 |
| Existing methods edited with signature preserved | 24 | 16 |

Cohesive used **29.3% fewer charged tokens** (uncached input plus output)
and changed **38.6% fewer production lines**. It used fewer tokens in
seven pairs and changed fewer lines in all eight. The token difference
was 39.5% with build-only verification and 18.6% with executable
verification. Each estimate covers just four pairs.

| Parent / repeat | Verification | Tokens, C# / Cohesive | Changed lines, C# / Cohesive |
|---|---|---:|---:|
| 2 / 1 | Executable | 22,459 / 14,850 | 29 / 22 |
| 3 / 1 | Build | 21,113 / 15,711 | 29 / 23 |
| 1 / 1 | Executable | 21,274 / 21,409 | 39 / 22 |
| 4 / 1 | Build | 20,554 / 11,950 | 47 / 22 |
| 2 / 2 | Build | 21,016 / 8,698 | 31 / 23 |
| 1 / 2 | Build | 23,106 / 15,545 | 39 / 23 |
| 4 / 2 | Executable | 20,329 / 15,014 | 45 / 23 |
| 3 / 2 | Executable | 17,119 / 14,822 | 34 / 22 |

All 16 authors derived EquipmentPools from AdditionalEquipment. The
[conventional example](results/Conventional-4-2-final.cs) extends the
history reader and change handling. Its [Cohesive counterpart](results/Cohesive-4-2-final.cs)
registers the pool table and declares an optional AsOf relationship
that drives both reads and invalidation. Production line counts include
the getter and exclude the supplied contract, SDK and scratch checks.
The [method counts](summary.json) exclude properties.

The original implementation token gap was 12.9%. The fresh authors,
updated SDK and revised documentation changed together. Even the
unchanged conventional arm spent 57,219 tokens on verification this time,
up from 41,644. These two small cohorts cannot isolate the effect of
automatic getter recognition on effort.

## Comprehension and impact

All 16 [read-only reviews](reviews.json) correctly resolved every
assignment name (88/88 per stack), pool (88/88), ordered summary (40/40),
current refresh set (80/80) and actual summary change (80/80).
The only misses concerned [event 2](../questions.md). Shortening a pool
interval changes B’s summary alone. A, B and C all need refreshing
because they share the affected owner. Both conventional reviews of
parent 1 and the first Cohesive review of parent 2 predicted B alone.

| Read-only outcome | Conventional C# | Cohesive |
|---|---:|---:|
| All predictions correct | 6/8 | 7/8 |
| Proposed refresh sets | 78/80 | 79/80 |
| Charged tokens | 77,525 | 59,166 |

The read-only packets were byte-identical to the [first study](../README.md),
where each arm scored 6/8. The reviewers never saw the SDK change.
The difference of one review illustrates variation across fresh sessions.

## Previous draft diagnostic

The three earlier implementations that failed at startup now **pass all
90 checks unchanged**. Their source hashes are the same as in the
[original archive](../results/results.json). Each reopened in a separate
process with the sources hidden. The [reference](Cohesive.cs) also passed
after removing just its ShapeIgnore attribute.

| Original Cohesive draft | Previous SDK | Automatic getters |
|---|---|---|
| [4-1](../results/Cohesive-4-1-draft.cs) | Relation construction failed | 90/90 and reopen |
| [2-2](../results/Cohesive-2-2-draft.cs) | Relation construction failed | 90/90 and reopen |
| [1-2](../results/Cohesive-1-2-draft.cs) | Relation construction failed | 90/90 and reopen |

This [diagnostic](diagnostic.json) selects the previous failures. It
establishes that the SDK can execute those programs without edits. It
does not measure first-draft success rates for new authors. Original
grades remain unchanged.

## Behavior

The [SDK revision](https://github.com/cohesivesystems/cohesive/commit/a613ff958f37ade1915cadae286a732217ffb267)
leaves an ordinary derived getter outside a newly inferred nested result
shape. JSON still includes the value. In this example the application
computes EquipmentPools from the projected AdditionalEquipment details.
The SDK does not lower the grouping into SQL or track changes to the
getter body. Rebuild persisted documents after changing that computation.

The [inference convention](computed.md) uses property and constructor
metadata. A custom getter backed by storage without a matching constructor
parameter can look computed. JsonInclude retains that property. Explicit
ShapeIgnore remains supported. The conventional application is unchanged.

## Reproduction

The [protocol](protocol.md) keeps the original prompts, applications and
conditions. Use the original stage 23 Python module paths. The
[diagnostic runner](replay_getters.py) and original qualify_pools.py use
the stage 22 run directory as their previous campaign. The
[implementation controller](automatic_study.py) instead takes the
original stage 23 run directory to verify complete packet identity.
The original read-only controller uses the same [manifest](../reading.json).
Use check_automatic.py for the offline receipt checks.

Both original references passed all 90 checks and reopened. All eight
stage 22 starters passed the inherited 84 checks and failed first on
EV-23-1. The six [seeded defects](faults.json) failed at their expected
checks. The [sealed implementation inputs](manifest.json) retain the
same authoring order and review conditions.

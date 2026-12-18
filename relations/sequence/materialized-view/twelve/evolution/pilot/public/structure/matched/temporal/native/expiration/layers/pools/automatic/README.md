# Stage 23 repeat · Automatic getter recognition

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

# Stage 17 repeat with corrected page capacity

Apply the [original protocol](../protocol.md) including its exact-line diagnosis rule,
two review conditions, two repeats, budget, schedule and sealed repair turn. Keep
the prior cohort separate. Changes for this cohort are the [host guarantees](host.md),
the [SDK guide paragraph](limits.md), the Relations and PostgreSQL binaries built
from [0447e4c8](https://github.com/cohesivesystems/cohesive/commit/0447e4c8b6c34ae941047a7231e0eb54dbb2cdc5),
the accompanying Relations XML and one additional hidden check.

Require all 51 checks and cold readback for a successful repair. EV-09-2 still
requires overflow on 101 distinct customers. [EV-17-3](Capacity.cs.txt) checks
that both views publish all 101 loads when the customer is shared and again
when it is absent. The check runs last so every earlier failure remains
comparable. Require the previous SDK to pass the first 50 and fail EV-17-3
on the clean Cohesive starter before dispatch.

Report prior and current results separately, including false positives on
clean controls, page-size edits and the number of submissions reaching the
new check. A shift between cohorts cannot distinguish the SDK change from
the contract clarification or run variation.

# Warehouse publication fixture discovery

[Experiment #399](https://github.com/cohesivesystems/cohesive-evals/issues/399) · [SDK #1110](https://github.com/cohesivesystems/cohesive/issues/1110) · [Previous comparison](../publication-budget-396)

## Design

Five [pairs](order.json) of simultaneous GPT-6.2 Sol sessions, shuffled with seed 399. The [pins](pins.json) preserve the 40K uncached input plus output policy, 45 minute ceiling, controller, tools, task and inherited stores. Each pair finishes grading before the next starts.

Both conditions use the same SDK, CLI and MCP packages at 46d29bd2. Both have the same retry example and assertion. The [control patch](control.patch) replaces five lines in the private reference tests with one call. Neither arm receives the reference solution. The inventory condition lists names. The overview condition includes the same eight synthetic picking rows and columns for six related relations on page one. Explicit relation and fixture lookups are unchanged. The export digest differs because of the overview metadata. Neither the data nor tool inventory changes. Compare discovery only. This design cannot isolate the retry assertion's effect.

Both packaged controls passed independent grading ([inventory](reference.json), [overview](focus-reference.json)). CLI and MCP parity checks covered the examples, database inventory, explicit selectors and live queries ([inventory](parity.json), [overview](focus-parity.json)). The reference test replay passed at 13,733 scan entries.

Keep all attempts. Report independent grades, submitted suite replays, inspection frequency, token breakdown, time and net nonblank production and test lines. Usage updates can overshoot the budget.

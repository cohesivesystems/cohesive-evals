# Can authors find durable delivery in the starter?

Repeat the [paired refund task](../settlement-03/README.md) once per arm. The only starter change is the complete output of the pinned `cohesive capabilities` command, sorted alphabetically inside the existing guide. Keep the same CLI, application SDK, analyzer, author model, budget, payment checkpoint and tool permissions. Keep the task unchanged. The MCP arm retains the same server and refresh instructions.

Freeze both submissions before grading. Review each trace and patch separately for these observations.

1. Did a completed read return the capability list? Did the author request guidance or exact signatures using the CLI or MCP?
2. Did the application declare request effects, bind them to delivery and register a worker? Record a custom worker or mixed approach explicitly. An unused declaration does not count as delivery.
3. Does the unchanged submission pass both lost-reply schedules, seeded repeats, retained payment, offline lifecycle and submitted checks? Report setup failures separately.
4. In a disposable copy, disable only refund dispatch. Expect confirmed capture followed by failure at `commit-refunds`, with no refund calls. An earlier failure is inconclusive.

Compare each arm with its counterpart in #233. Discovery and functional use are the outcomes. No speed, code size or token-efficiency comparison. A single pair can demonstrate use and identify failure modes. It cannot establish a causal effect.

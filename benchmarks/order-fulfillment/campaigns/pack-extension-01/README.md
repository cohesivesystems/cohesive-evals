# Pack extension across four fulfillment starters

[Task and controls](../../tasks/pack-extension/README.md) · [Frozen plan](../../tasks/pack-extension/freeze.json) · [Cohesive starter and package hashes](cohesive-inputs.json)

## Design

Five blocks each launch four concurrent, isolated Codex sessions in seeded order. Each session uses gpt-6.2-sol with a 45-minute limit and 60,000 uncached input plus output tokens. The controller stops on a usage update, so a final turn can overshoot. Every arm receives the same business contract, its own architecture instructions and its own starter. Each trial starts from a restored database. No previous trial's edits carry forward.

For Cohesive we froze the [enhanced package documentation from #293](../../../sdk-discovery/evidence/atomic-summaries-01/README.md) at ebc9922b on the 689adb2b runtime binaries, with the b77c7b00 discovery tooling and read-only CLI access. The application package bytes are checked against the prior experiment and the complete starter and CLI trees are hashed. This is a private benchmark freeze. No new public SDK version was released. MCP was disabled.

| Starter | Production lines | Test lines | Command approach |
|---|---:|---:|---|
| Cohesive | 913 | 124 | Process.Atomic, transitions, relation query and PostgreSQL binding |
| Native Alchemy | 449 | 54 | Shipment aggregate and PostgreSQL warehouse |
| Raw SQL Alchemy | 359 | 45 | Direct PostgreSQL transaction |
| Conventional C# | 535 | 3 | Domain code and Npgsql transaction |

The comparison measures the whole development setup. Differences in starter size, existing tests, language and required architecture all contribute. Five attempts per setup on one task give descriptive results only.

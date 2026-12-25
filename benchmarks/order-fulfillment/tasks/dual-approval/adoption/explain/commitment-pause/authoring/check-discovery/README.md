# Did authors discover `cohesive check`?

**Neither CLI author attempted it.** Both searched installed SDK files. Neither requested CLI help, ran a project check or added a preflight branch. The same was true of the [#352](../fresh/README.md) CLI pair. Only the CLI pair had the tool. Four sessions on one task cannot establish how often other authors would find it.

[Protocol](protocol.md) · [Assignment](pins.json) · [Original grades](results.json) · [Command signals](signals.json) · [Offline replay](offline.json) · [Reproduce](REPRODUCE.md)

## What the authors saw

- **1 CLI** searched the SDK XML for participant grants, point reads and HTTP responses, then inspected the generated export.
- **2 CLI** used a temporary inspection project to examine PostgreSQL locking and transitions. Commands 19 and 23 printed the compiler-generated name for `ValidatePartitionRowAsync`. Neither output showed the CLI command. The author saw the Boolean diagnostic in a build and searched for `TryTransition` before time ran out.
- In a separate smoke test, `cohesive --help` listed `check`. After restore, checking the unchanged starter returned `check.unsupported`. Authors would have to enable the project flag and register a preflight branch. There was no live database in the author environment.

The command screen records leads, including SDK symbols. Manual review found no command-level exposure in captured output. Command 18 in 2 CLI lacks output. It requested assembly inspection, not a CLI check. The controller logged shell compatibility and late-item warnings around the first CLI turn. Metering reconciled and every submitted tree matched its workspace. The conclusions concern recorded commands, not what authors recognized.

## First submissions

| Assignment | #352 | New first failure | Charged tokens, #352 → repeat |
|---|---|---|---:|
| [1 source](submissions/1-source.patch) | Migration | Service registration rejected `reservation.Entity.Partition` as possibly absent in the expiry policy read | 61,262 → 60,717 |
| [1 CLI](submissions/1-cli.patch) | 26/27 | PostgreSQL rejected a parameterized insert combined with DDL in a prepared statement, SQLSTATE 42601 | 60,159 → 62,549 |
| [2 CLI](submissions/2-cli.patch) | Registration | COHPC004 at `!approval.Outcome`. The transition already returns a Boolean | 61,890 → 60,786 |
| [2 source](submissions/2-source.patch) | 25/27 | Service registration rejected `order.Entity.Partition` as possibly absent in the expiry policy read | 60,478 → 61,131 |

The first schedule stopped at build or setup in every slot. Each has 26 blocked schedules. No behavioral pass or failure can be inferred. Separate startup reproductions recovered the two truncated `expr.result.typeMismatch` messages. Both authors had checked that the outer entity existed. The process compiler still considered its partition nullable or absent where a required identity was expected.

Only 1 CLI added an executable regression script. No run of that script was recorded. 2 source ran the existing application tests successfully. No submission included the required handoff, so each received 0/5 on the dependency map. All hit the budget. The differences in charges measure overshoot.

| Assignment | Uncached input | Output | Captured shell bytes | Commands | Starter C# files visible |
|---|---:|---:|---:|---:|---:|
| 1 source | 53,318 | 7,399 | 198,542 | 23 | 10 |
| 1 CLI | 51,929 | 10,620 | 186,887 | 23 | 13 |
| 2 CLI | 54,470 | 6,316 | 207,607 | 23 | 11 |
| 2 source | 54,896 | 6,235 | 217,458 | 25 | 15 |

## Would preflight have helped?

After each freeze, a separate copy enabled only the existing `PartnerApi` service check. No grading feedback, migrations, live connections or required-row declarations were involved.

| Copy | Offline result | Relationship to the first failure |
|---|---|---|
| 1 source | `PostgresAtomicProcessException` with `expr.result.typeMismatch` | Exposed the same startup error offline |
| 1 CLI | `processes.unreachableRejection` at approval | Identified a second issue. The check does not run migration SQL |
| 2 CLI | `check.build` with COHPC004 | Repeated the existing compiler error. No service check ran |
| 2 source | `processes.unreachableRejection` at approval | Strict rejection analysis ran first and obscured the separate partition error |

The next comparison should make service preflight available in the starter's existing offline development path without changing the ticket. Record whether the author sees a specific diagnostic, acts on it and reaches live grading. Separately, test whether a guarded point read can supply the required partition identity and whether one failed preflight step can report independent findings.

## Controls

The [released SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-6004aac1) and matching CLI replaced b5a4ae15. Source, ticket, guides, controller, checkpoint and budget were held fixed. The reference passed all 27 schedules and all six deliberate faults hit their named assertions before launch. These are fresh development trials. The decline from two runnable submissions to zero does not isolate an SDK regression.

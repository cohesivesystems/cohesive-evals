# Fulfillment transfer · Codex results

[Study #253](https://github.com/cohesivesystems/cohesive-evals/issues/253) ·
[Protocol](README.md) · [Attempt evidence](codex-trials.csv) ·
[MCP outcomes](codex-mcp.csv) · [Discovery study](../../../sdk-discovery/evidence/screen-01/README.md)

The [scope changed during execution](https://github.com/cohesivesystems/cohesive-evals/issues/253#issuecomment-7716987917).
This report covers the prescheduled Codex subset, three repetitions of four
requests on six stacks. Claude is paused and excluded throughout. The SDK,
starter trees, images, evaluator and request digests stayed fixed. The
[plan](../../../../experiments/fulfillment-transfer-v1.json) records the versions.
The charged budget counts uncached input plus output. Gross tokens include cache
reads. A session can exceed 60,000 at the last usage update. We graded the saved work.

## Results

| Stack | Behavior | Tests | Median charged | Median gross | Median Δ production LOC | Median Δ test LOC | Total charged |
|---|---:|---:|---:|---:|---:|---:|---:|
| Conventional C# | 12/12 | 12/12 | 29,895.0 | 414,044.5 | 56.0 | 147.5 | 386,208 |
| Cohesive | 12/12 | 12/12 | 41,745.5 | 431,408.0 | 67.5 | 148.0 | 492,656 |
| Cohesive + CLI/MCP | 12/12 | 11/12 | 43,183.5 | 707,849.5 | 65.5 | 181.0 | 566,851 |
| Conventional TypeScript | 12/12 | 12/12 | 22,210.5 | 221,959.5 | 38.0 | 130.5 | 262,091 |
| Effect | 12/12 | 12/12 | 21,716.5 | 204,942.5 | 36.5 | 124.5 | 266,909 |
| Alchemy | 12/12 | 12/12 | 24,981.5 | 244,043.0 | 37.5 | 157.5 | 379,188 |

All 72 attempts passed the independent evaluator. Five reached the token
threshold. Conventional TypeScript cost fewer charged tokens than Alchemy
in 10/12 pairs, and Effect in 11/12. Their median paired savings were
3,861.5 and 2,357 tokens respectively. With no variation in independent
grades, this study cannot establish a correctness advantage.

Medians include all attempts. Production and test LOC are changes in nonblank
source lines, including comments. They measure editing volume imperfectly.
A replacement can have zero net LOC. The initial applications also differ in size.
A passing participant command can include inherited tests. The independent grades
cover the cases in the protocol and cannot establish native adoption or throughput.

## Where Alchemy saved effort

Pairing by task and repetition, Alchemy used fewer charged tokens than plain
Cohesive in 10/12 comparisons. The median paired saving was 5,799 tokens and
13 net production lines. The aggregate difference of 113,468 charged tokens
comprised 88,152 uncached input and 25,316 output tokens. The input component
does not distinguish reading SDK documentation from reading project code or
test output. Starting production LOC was 359 in Alchemy, 945 in both Cohesive
arms, 535 in conventional C#, 316 in conventional TypeScript and 329 in Effect.

| Paired difference, Cohesive minus Alchemy | Median charged tokens | Median production ΔLOC | Median test ΔLOC |
|---|---:|---:|---:|
| Partial release | 21,953 | 7 | 127 |
| Remainder cancellation | 11,369 | 40 | 70 |
| Ranked picking | 2,097 | 12 | −54 |
| Dispatch view | 4,972 | 14 | 19 |

The following observations come from reviewing the changes. They describe
these applications. The experiment varies the language, stack and starting
code together, so individual API effects cannot be isolated.

- **Release.** In repetition 3 the Alchemy host calls the same decision and
  event handlers declared on its aggregate. It persists a snapshot under a
  database lock. The Cohesive starter already used a lifecycle machine.
  Its author added a packed-to-packed edge, transition checks and assignments.
  Cohesive also supports plain guards and assignments. The machine is optional.
- **Cancellation.** All three Alchemy changes use explicit PostgreSQL order
  locking and inventory updates. Repetition 1 also adds an Alchemy command
  and event. Plain Cohesive repetition 1 uses SQL, while repetitions 2 and 3
  coordinate local transitions within a transaction. Repetition 3 changes
  six production files versus three for Alchemy. Its extra code includes
  separate typed inventory and order rules, mappings and bindings.
- **Replay.** In Cohesive repetition 3 a newly applied cancellation returns
  true and triggers the stock credit. A repeated cancellation returns false.
  The handler recognizes the recorded cancelled amount and returns the prior
  balance. Other invalid states return conflict. Stock rejection throws before
  commit. Participant checks cover integer overflow and verify that both stock
  and the original packed order survive rejection. The independent evaluator
  covers both serial orders and three races. A typed result distinguishing
  applied, replay and ineligible would make the decision easier to follow.
- **Reads.** In repetition 3 both authors sort ready rows in memory using
  UTF-16 ordinal order before taking 50. Both dispatch solutions use PostgreSQL
  triggers and guard upserts with IS DISTINCT FROM to preserve unchanged rows.
  These passes show agreement on the tested behavior. Neither demonstrates
  database-side top-K scaling or native projection adoption.

## SDK discovery and failures

Across the [54 Codex discovery trials](../../../sdk-discovery/evidence/screen-01/trials.csv)
all three exposures passed 18/18 behavioral checks and achieved 15/18 correct
native uses each. All nine access solutions performed manual checks. In the
application, the CLI/MCP condition cost more than plain Cohesive in 9/12
pairs, with a median paired difference of 9,884 charged tokens.

The snapshot-free configuration limits what this comparison establishes.
The tool inventory exposed MCP lookup even though the sidecar was intentionally
started without a semantic workspace export. All 15 lookup calls in four
sessions failed on the absent snapshot. The pinned [lookup implementation](https://github.com/cohesivesystems/cohesive/blob/bb2f8e534d77407a2228d20f229f5f0193aaf1d6/src/adapters/Cohesive.Adapters.Mcp.Development/DevelopmentTools.cs#L59-L67)
calls workspace.InspectInputs. The 26 successful learn calls and two unknown
topic errors are separate. We counted completed tool events in the original
local sessions because the condensed transfer audit omits MCP events.
These results cannot predict the cost of working MCP signature lookup.

The single failed participant command was CLI/MCP cancellation repetition 1.
Four CS1061 errors accessed Kind on OfflineTransitionResult. The offline API
exposes Decision.Kind while the PostgreSQL result exposes Kind directly.
Changing only those four accesses in an isolated copy passed the participant
suite against the original checkpoint. Its original failing grade remains.
The observed lookup failures do not establish a cause for the compile error.

## Next controlled checks

1. Coordinate [package-only lookup and catalog guidance](https://github.com/cohesivesystems/cohesive/issues/788#issuecomment-7717453805)
   with the SDK owners. Qualify a known signature without an export, or expose
   only supported tools with a CLI fallback. Keep this cohort as recorded.
2. Hold the SDK and evaluator fixed. Compare a Cohesive starter that uses
   direct status guards and assignments with the existing machine-bound
   starter. Qualify both on the same original behavior before authoring.
   If testing XState, add a distinct Alchemy + XState condition and describe
   the lifecycle responsibilities covered in each starter.
3. For a stronger correctness signal, check concurrent duplicate cancellations,
   rollback on rejected inventory credit and recovery after commit before the
   caller receives a response. Keep those new checks separate from this score.

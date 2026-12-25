# Defect prevention during a stop cancellation change

**All 16 first drafts passed.** Every author preserved the 28 inherited checks and satisfied all three new checks plus cold readback. Verification left every submission byte-for-byte unchanged. The independent final runs confirmed all passes. There were no blocked checks or unsupported observations. The study found no difference in observed regression rates.

**Cohesive reduced the number of places where an author could omit the rule.** All eight Cohesive authors changed one line in the child relation, as in [trial 2](results/Cohesive-2-1-final.cs#L41).

```csharp
var stops = loads.Children<Stop>(s => s.LoadId).Where(s => !s.Cancelled);
```

In every conventional submission, the author applied the same rule at four independent sites. For example, trial 2 changed the [bounded stop read](results/Conventional-2-1-final.cs#L288), [stop event ownership](results/Conventional-2-1-final.cs#L186), [facility reverse lookup](results/Conventional-2-1-final.cs#L123) and [alias reverse lookup](results/Conventional-2-1-final.cs#L209). Both designs projected visits from already filtered rows. Neither needed a separate display filter.

| Outcome across eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| First drafts passing all checks and readback | 8/8 | 8/8 |
| Inherited checks failing on first drafts | 0/224 | 0/224 |
| New checks passing on first drafts | 24/24 | 24/24 |
| Final applications passing all checks and readback | 8/8 | 8/8 |
| Application cancellation decisions per submission | 4 | 1 |
| Changed regions per submission | 4–6 | 1 |
| Median changed member entries | 3.5 | 1 |
| Total added plus deleted application lines | 106 | 16 |
| Drafting tokens | 86,154 | 85,902 |
| Verification tokens | 25,569 | 38,733 |
| Total charged tokens | 111,723 | 124,635 |

The manual site count treats repeated predicates in different SQL statements as independent decisions even when both sit in one C# method. The [omission controls](#omission-experiment) show that three partial changes can yield correct visible documents while refreshing the wrong loads. The smaller change surface is evidence of consolidation in these implementations. No author actually made those mistakes.

### Verification cost

Drafting differed by only 252 charged tokens. Cohesive used **11.6% more overall** and cost less in three of eight pairs. All 16 authors built successfully. All eight Cohesive authors additionally ran temporary offline examples, issuing 14 commands containing dotnet run. Conventional authors issued none. In Cohesive trials 3–1 and 4–2, two preview attempts each exceeded a customer-path row limit. Both authors adjusted temporary examples and reran successfully without editing Search.cs. The extra checks and retries are included. This study did not randomize verification strategies.

| Starter and repetition | Conventional tokens | Cohesive tokens |
|---|---:|---:|
| 1–1 | 16,746 | 15,441 |
| 1–2 | 13,302 | 15,953 |
| 2–1 | 15,912 | 15,416 |
| 2–2 | 16,486 | 12,564 |
| 3–1 | 13,219 | 21,129 |
| 3–2 | 12,540 | 13,811 |
| 4–1 | 11,587 | 15,611 |
| 4–2 | 11,931 | 14,710 |

See the [per-session evidence](results/results.json) and [draft and final applications](results/). The two repetitions share starter code. One well-specified change across four bases cannot establish a population defect rate. A stronger follow-up would change the rule again so visibility differs by output and measure whether each arm keeps the exceptions consistent.

## What changed

A cancelled stop must disappear from Load Search. A page with 100 active stops and two cancelled ones must still fit. The cancelled stops cannot cause facility or alias lookups. A cancellation refreshes the previous active owner, a reactivation refreshes the new active owner and a move between two cancelled images refreshes neither. If a second active visit still uses the facility, it must continue to participate.

### Omission experiment

I removed one decision at a time from two previously passing [stage 12 applications per stack](../chains/results/results.json), outside the fresh cohort. These ten [controls](omissions.json) reproduced the following results on both implementations.

| Decision omitted | Observed result |
|---|---|
| Conventional stop read filter | Source row limit exceeded at EV-12-1 |
| Conventional facility ownership filter | EV-12-2 refreshed A after its last active visit was cancelled |
| Conventional alias ownership filter | EV-12-2 also refreshed A unnecessarily |
| Conventional stop event filter | EV-12-3 refreshed A and B on a move between cancelled images |
| Cohesive child relation filter | Source row limit exceeded at EV-12-1 |

Both applications can omit the entire filter. In these Cohesive implementations, removing it restores the exact stage 11 source. There is no separate application predicate for each reverse path to remove. No credit was awarded for unrun mutations. The three conventional partial omissions compiled and reached incorrect refresh sets. Those are real failure modes even when the displayed stops are correct. They are not observed author errors. The conventional authors could choose a different design to centralize the rule.

## Method

The [protocol](protocol.md) and [input hashes](manifest.json) were committed before authoring. Two repetitions used each of four matched pairs of [stage 11 cumulative submissions](../chains/results/), reversing arm order on repetition. These are eight pairs from four related bases. Every starter had passed the prior 28 checks and cold readback. Under the new contract all eight untouched starters hit the row limit during EV-12-1, after the inherited checks. This validates that the new task demands a behavioral change.

Fresh gpt-6.2-sol sessions received the existing stage 12 contract, schema, stage 11 application, offline project and dependencies, plus the [qualified guide](../SDK.md) on Cohesive. Four sessions ran at a time. Each shared 60,000 charged tokens and 45 minutes across [implementation](draft.md) and [verification](verify.md). The controller copied Search.cs and hashed the first transcript before releasing the verification prompt. No hidden test feedback reached the authors. This measures a deliberately separated pre-build draft, which can include self-review. It cannot identify every false start during editing.

The original PostgreSQL and MongoDB suite ran on each sealed draft and final application separately, even for identical files. Grading began on completed pairs while later authors worked. No elapsed-time advantage is inferred under concurrent load. The first 28 checks exercise inherited requirements. EV-12-1 through EV-12-3 exercise the new requirements. The suite stops at a failure. Runtime errors, unsupported SQL observation, build failures and cold readback failures remain distinct from named behavioral failures.

[Evidence collection](evidence.py) reconciles token events with cumulative usage, grades with source and scorer hashes and submissions with their starters. Charged tokens count uncached input plus output. Churn counts added plus removed lines. Regions are zero-context Git hunks ignoring whitespace and blank lines. The [existing Roslyn profiler](../quality/Program.cs) compares method signatures and tokens. A changed signature can count as both a dropped and added member. These are descriptive application measures. SDK internals, host-supplied contracts, temporary verification programs and generated artifacts are outside the change counts.

## Reproduction

From this directory, use the [public-plan environment](../../../README.md) with this directory, its parent MATCHED, and the sibling defects directory on PYTHONPATH. Use the pinned LOCKED packets, MATRIX qualification and BINARY helper with a new scratch RUN. Check the archived results offline with the first two commands.

```sh
python3.13 check_prevention.py
python3.13 summary.py
python3.13 study.py controls "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$RUN"
python3.13 study.py prepare "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$RUN"
python3.13 study.py validate "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$RUN"
python3.13 omissions.py "$MATCHED" "$LOCKED" "$MATRIX" "$RUN"
```

Only use the live action with a separately authorized cohort. Run grade on sealed submissions. The original run graded pairs as they became available. For a fresh replay the grade action runs the same driver after all sessions complete.

```sh
python3.13 study.py live "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$RUN"
python3.13 study.py grade "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$RUN"
dotnet build ../quality/Profile.csproj
python3.13 evidence.py "$MATCHED" "$LOCKED" "$BINARY" "$RUN" "$RUN/results"
```

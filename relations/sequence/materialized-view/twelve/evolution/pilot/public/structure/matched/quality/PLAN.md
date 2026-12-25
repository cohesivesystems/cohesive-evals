# Load Search fitness pilot

[Issue #354](https://github.com/cohesivesystems/cohesive-evals/issues/354) proposes several hypotheses. The agreed pilot leaves the protocol, obligations and scores unchanged.

**Decision to make:** When the next requirement arrives, can a maintainer predict what will change, implement it correctly and leave unrelated behavior intact? Report the dimensions separately. A smaller application may depend on a more complex SDK.

## First scorecard

| Dimension | Outcome | Evidence and limits |
|---|---|---|
| Correctness | Attempts passing every applicable check / attempts, plus named checks satisfied / applicable | Retain compile, runtime, unsupported observer and setup outcomes separately. Never convert an unsupported observation to a behavioral failure. |
| Regression | Prior passing checks now failing / prior passing checks actually rerun | Match by stable behavior ID. Mark replaced and missing checks. Show frozen grades and diagnostic replays separately. |
| Change scope | Components added, removed and modified, edit regions and changed statements per requirement | Compare each sealed predecessor with its submission. Show raw and formatting-insensitive diffs. Flag moves and signature changes. Count public API, generated, application and SDK changes separately. |
| Independence | Domain changes reaching infrastructure and the reverse | Count pure infrastructure and mixed sites separately for a domain change. Reverse for infrastructure work. Keep thin registrations separate. |
| Effort | Charged tokens, elapsed seconds, commands, build retries and verification attempts | Include failures, show first edited build and later cost, and report successful checks alongside effort. |
| Understanding | Correct answers, impact precision and recall, time and context consulted | Separate humans and fresh read-only agents. Measure directly before editing. Report familiarity, abstentions and confidence. |

## Pilot sequence

1. **Retrospective, stages 10–14.** Use both arms of the four cumulative GPT chains. Measure the starting code before each change. Pair on stage and chain, show all pairs and ranges, and retain the same-chain dependence. Compare cumulative and reviewed starters separately. Use the existing SQL observer and grade records. The documentation experiment uses the same original stage 9 and 10 predecessors in every condition. Never promote a new stage 10 output into stage 11.
2. **Calibrate the diagnostics.** Use Roslyn for authored lines, domain and mixed lines, Sonar cognitive complexity, embedded query lines, unchecked reader accesses and distinct entity/method sites. Sum counts before computing rates. Keep peak method complexity separate. Map contract symbols and SQL/Mongo aliases, including indirect field access. Publish ambiguous cases and unknown coverage. Two independent reviewers classify a balanced sample before seeing outcomes. Report the raw confusion matrix, agreement and adjudicated changes. A reference to a driver type alone does not constitute a mixed rule. Count one shared rule once and separate callers from implementations.
3. **Test comprehension.** Ask which roots refresh after an alias moves, what a missing customer does, and what cancellation changes. Predefine answer keys from the contract and independent fixtures. Ask for impacted behaviors before showing the change. Use balanced task ordering, fixed budgets and no score feedback. Use a separate cohort to avoid priming authors. Measure one-search recall, compiler-checked references and context footprint only against reviewed site inventories.
4. **Test independence.** Cross one new relationship with correlated source-read tracing. Run each alone, then both orders. Observe actual reads independently and match spans, including failures, empty results, batching and retries. Report new operations inheriting policy without additional policy edits / eligible new operations. Compare the marginal second-step cost to that change alone in each order.
5. **Adoption.** Keep descriptive metrics diagnostic until repeatable scoring and held-out prediction within a change family are demonstrated. Reserve future changes for validation. Avoid a weighted winner. Load Search evidence stays on #300. Use #354 to coordinate definitions before shared protocol changes. Other evaluations retain their own controls, SDK pins and grades.

## Exploratory feasibility check

Four paired chains per stage. Medians are per application file. Regions are zero-context Git diff hunks. Complexity sums Sonar's C# metric over ordinary methods and explicit constructors. This misses SQL semantics, SDK internals and the mental effort of learning a fluent API. In this sample the Cohesive metric has no variation and cannot rank its changes.

| Stage | C# regions | Cohesive regions | C# cognitive | Cohesive cognitive |
|---|---:|---:|---:|---:|
| 10 | 7 | 4 | 47 | 0 |
| 11 | 10 | 3 | 46 | 0 |
| 12 | 6 | 1 | 46.5 | 0 |
| 13 | 5.5 | 1 | 46.5 | 0 |
| 14 | 27.5 | 4.5 | 60 | 0 |

All 20 paired transitions had fewer raw regions in the Cohesive arm. These observations concern change dispersion. They do not establish superior comprehension, regression prevention or an effect on developer time. Stage 14 includes substantial movement across types, so signature-based add/drop counts overstate independent edits.

To reproduce from this directory with .NET 10 and the repository on PYTHONPATH, run `dotnet build` then `python3.13 analyze.py`. The script checks both source hashes against the cumulative archive before comparing. The preliminary component key includes type, method name and parameter types. A changed signature counts as removal and addition. Local functions remain inside their containing member. Ignore comments and whitespace when comparing member tokens. A parse error or ambiguous member key stops the run.

## Preliminary application profile

Each cell gives the conventional C# median followed by the Cohesive median across the original four GPT chains. The static classifier has not had independent reviewer calibration. Keep these numbers diagnostic. A zero says the selected signal was absent from application methods under this vocabulary. The SDK and database still perform the underlying work.

| Stage | SLOC | Domain SLOC | Mixed SLOC | Cognitive | SQL lines | Reader accesses | Entity sites |
|---|---:|---:|---:|---:|---:|---:|---:|
| 10 | 317.5 / 74 | 8 / 37 | 209.5 / 0 | 47 / 0 | 77.5 / 0 | 29.5 / 0 | 35.5 / 14 |
| 11 | 340.5 / 79 | 9 / 41 | 232 / 0 | 46 / 0 | 94.5 / 0 | 32.5 / 0 | 38.5 / 15 |
| 12 | 342 / 79 | 10 / 41 | 234 / 0 | 46.5 / 0 | 97 / 0 | 32.5 / 0 | 38.5 / 15 |
| 13 | 357.5 / 79 | 9 / 41 | 250 / 0 | 46.5 / 0 | 105.5 / 0 | 35.5 / 0 | 37.5 / 15 |
| 14 | 418.5 / 104.5 | 9 / 54 | 274 / 0 | 60 / 0 | 107 / 0 | 36.5 / 0 | 41.5 / 19 |

Ignoring whitespace and blank lines preserved the direction in all 20 paired region comparisons. The [new guide experiment](../paths/README.md) showed substantial differences in tokens despite equal median regions in each condition. Neither comparison establishes that structural measures predict comprehension.

## Diagnostic profile v0

This [Roslyn prototype](Profile.cs) runs locally on the application file from each sealed pair. The score remains the original independent grade. Keep the detailed method output for review before relying on category labels. SDK internals, contract code, fixtures, test projects, temporary preview scripts and the framework work needed to add these capabilities are outside this application profile.

* `sloc` counts nonblank lines spanned by syntax tokens, excluding comment trivia. This is separate from the pilot's cloc count. Type headers, fields, properties, primary constructors and imports remain outside the four member buckets. The analyzer rejects syntax errors and the rollup checks for overlapping member counts.
* The initial unit is an ordinary method or explicit constructor including its local functions. Pure Domain requires contract symbols or recognized physical names without execution signals. A simple constructor or expression-bodied delegation through the listed registration and forwarding calls counts as Boundary Wiring with no decision, query, read, await or throw. Tangled combines domain and execution signals. Remaining methods default to Pure Infra, including unrecognized generic helpers. The full vocabulary, member lines, labels, aliases and signals are available for review. This is a provisional lexical classification. Indirect calls, helpers, SQL fragments and unrelated uses of the same names can change it.
* `cognitive` sums SonarAnalyzer.CSharp 10.38.0.16364 over members. Peak method complexity is a separate maximum. Control flow inside embedded SQL and SDK behavior is invisible to this metric.
* `query_lines` counts distinct source lines of recognized SQL strings in members, including raw and interpolated strings. The opening word comes from literal content. Partial clauses outside the vocabulary, computed strings, JSON paths and field initializers may be missed. `positional_reads` counts listed one-argument reader methods including null tests and literal indexers on the listed reader names. These are access sites, including repeated reads of a column, without semantic type resolution.
* `entity_sites` counts unique physical input types per non-wiring member. Entity detection uses exact syntax names and the explicit table vocabulary in SQL or direct string literals. A member mentioning the same input in SQL and C# contributes once. Derived DTO names can affect method classification but do not add physical input sites. Column-only mentions without a recognized table and dynamic names need manual review.
* Git regions use a zero-context Myers diff with the indentation heuristic disabled. A second count ignores whitespace and blank lines. Both count moves, and whitespace suppression may hide changes inside string literals. Neither count estimates total human effort. Member lists distinguish edits from additions and removals. Retain the actual prior source when reviewing renames.

Run `python3.13 check.py` after building for a synthetic check including nullable parameters, LINQ, table wiring, interpolated SQL, raw reader access and a ternary. The full `analyze.py` run writes per-transition profiles, component lists, starting counts and classification evidence to `obj/pilot.json`. Results include the 40 historical transitions and 32 new fixed-starter sessions. Never pool the two designs. The classifications need independent review before adoption.

# Evaluating application evolution and SDK coverage

**Draft for review.** Start with [Load Lifecycle](load-lifecycle/README.md).
This plan applies to new studies. Existing experiments retain their pins,
budgets, definitions and scores. See the [benchmark landscape](../BENCHMARKS.md)
for the broader research questions.

Do implementations preserve more business rules as requirements interact?
Which responsibilities can a framework reliably derive, which still need
application code, and what overhead does it add when its features do little?

## Build the task set before choosing a solution

1. Collect requests from domain practitioners, incident reports and product
   backlogs. Retain a sanitized source, acceptance examples and the reason a
   user needs the change. Label invented scenarios as designed probes. A domain
   reviewer checks plausibility independently of the SDK team.
2. Write the behavioral contract without API names. Record prior obligations,
   what may change and what must survive. Inventory the smallest independently
   testable responsibilities before looking at candidate implementations.
3. Have two reviewers classify each task against a pinned SDK before seeing
   outcomes. Resolve disagreements in the manifest, retain the initial labels
   and record evidence for the capability and the mechanism expected to help.
   A later SDK extension creates a new condition. Keep the original label.
4. Select difficulty by interaction count, history depth, external boundaries
   and verification access. Include counterexamples in each track. Reserve a
   different requirement or domain for transfer before SDK development.
   Seal its details with an independent evaluator. Report unavailable and
   rejected tasks with reasons to expose selection bias.

| Stratum | Decision rule at the pin | Example prediction to test |
|---|---|---|
| Aligned | An existing capability handles the central responsibility | A derived view tracks a moved assignment with fewer stale owners |
| Adjacent | A relevant capability exists, but application coordination remains | Two loads compete for one vehicle even though each local transition is legal |
| Independent | No special capability is expected to help the core operation | Decode an external carrier file and report malformed records |

Choose one primary stratum by the requested change, tag secondary mechanisms,
and report each stratum separately. Sample at least one task per stratum
before claiming coverage of a track. A deliberately balanced panel estimates
performance on those tasks only. Estimating real-world coverage requires an
independently sampled backlog and its observed mix.

## Portfolio

| Track | Aligned probe | Adjacent probe | Independent control |
|---|---|---|---|
| Load Lifecycle | Guard dispatch and publish state | Preserve reservations through split deliveries | Parse a carrier manifest |
| Load Search | Update a dependent view | Expire a rolling window without a source write | Format an export |
| Warehouse | Rank grouped inventory | Migrate a live projection under concurrent writes | Decode scanner frames |
| Settlement | Calculate a charge with units | Correct previously settled quantities with an audit trail | Implement a partner checksum |
| Event evolution | Populate a declared event | Replay mixed historical revisions under new rules | Decode a legacy transport frame |
| Integration | Validate a typed request | Coordinate retries across an external boundary | Adapt a vendor pagination protocol |
| General application development | Enforce a field constraint | Explain a historical decision | Implement a routing heuristic |

These are proposed probes. The existing [fulfillment sequence](order-fulfillment/sequences/TASK-GRAPH.md)
supplies a precedent for prerequisite-aware scoring. Warehouse, fulfillment and
Load Search retain their own task histories. Do not pool their existing scores.

## Matched comparisons

Use conventional C#, Cohesive C#, conventional TypeScript and Alchemy Domain.
Report within-language contrasts first. Cross-language differences include
runtime, tools and ecosystems. If Effect is a substantial component of the
Alchemy solution, add an Effect-only control before attributing effects to
Alchemy. Record the exact Alchemy package and version. Shared adapters may
translate transport and reset fixtures. They must leave business rules,
invalidation and recovery inside the measured solution.

- Qualify idiomatic reference solutions and deliberate defects against one
  evaluator-owned contract. Publish the supported scope for each condition.
  An unsupported feature is a coverage finding. Keep the attempt separate from
  observed business failures.
- Freeze task and starter hashes, accepted histories, grader, package feeds,
  prompts, documentation, tools, model, budget, order and stop policy. Use the
  [shared harness](../cohesive_evals/harness/README.md) for isolated randomized
  blocks. Give each arm equivalent execution access. Record framework-specific
  guidance and its token cost.
- Separate reviewed starters, unfamiliar handoffs and cumulative chains.
  Run comprehension and impact prediction in independent sessions before
  disclosing test results. Preserve drafts before verification and finals
  before hidden grading. Compare faults present at both checkpoints separately
  from faults introduced during repair. Keep human and agent findings distinct.
- Calibrate with references and seeded defects first. Use a small pilot to
  estimate discordant pairs and confirm that the task discriminates. Before
  confirmation, size the study for a declared minimum useful difference,
  freeze the number of blocks and specify treatment of budget stops. Replace
  infrastructure failures only under the recorded policy. Publish attrition
  by arm and keep failures to build or start visible.

## Outcomes and denominators

The primary outcome is the share of observed final implementations with at
least one **regression or failed interaction**. A regression is a previously
passing obligation now observed failing. Report these two components separately,
alongside new feature failures. Also report strict success over valid attempts
including build and startup failures. Show how many finals lacked observable
interaction checks and bound the primary result by treating indeterminate
finals as all clean versus all defective. Never record masked checks as passes.

Use the [evolution scorer](../cohesive_evals/evolution.py) for raw outcomes,
prerequisite credit, preservation and regressions. Split added checks into
feature and interaction sets in each task manifest. Report preserved checks
over previously passing checks, with masked counts alongside. For a single
root cause breaking several checks, show both obligation failures and a
reviewed incident count. Keep loss of data or duplicated effects, incorrect
business decisions and presentation errors separate. Predeclare severity
before grading and publish the underlying counts.

Pair outcomes by model, task, starter lineage, verification condition and trial.
Report discordant pairs, absolute rate differences and uncertainty clustered
by independent lineage. For small pilots show counts and individual pairs.
Generated histories, retries, checkpoints and steps in a chain are repeated
observations. Report operations to first failure with clean histories censored
at their lengths. A perfect small sample cannot establish equal defect rates.

Secondary outcomes include exact comprehension and impact predictions,
production additions, deletions and edited regions relative to each starter,
test and generated code separately, charged tokens (uncached input plus output),
gross and cached input, time to first passing check, repair effort, latency,
allocation and retained memory. Report effort with completion and budget
stops. Complexity measures describe structure and require separate reader
evidence to support comprehension claims.

## Coordination between tracks

Keep manifests and scores with their track. Before scheduling, share the
task and pin, fixture needs, controller window and any proposed change to
shared measurement definitions. Report release after grading. Reuse the
existing outcome vocabulary and identify mismatches before combining reports.
In particular, distinguish a lost reply after commit from worker failover,
a SQL read exercise from an aggregate write, and a reconstructed reference
from a fresh author submission. Keep the original baselines available.
Propose common scorer changes separately with old and new fixture replays.

## Responsibility and discovery record

For each fixed responsibility record the task, obligation IDs, business rule,
implementation site, condition and pin, owner, evidence, remaining manual work,
observed failure and proposed transfer test. Use one primary owner per item.
Split mixed items consistently across all arms before counting.

| Owner | Evidence needed |
|---|---|
| Application | Explicit business decision or handwritten coordination in the submission |
| Derived | A declaration plus an inspected plan or replay showing the inferred behavior |
| Library or runtime | A configured reusable mechanism with an exercised contract |
| External | Behavior delivered by a named dependency outside the application |
| Unknown | Evidence is insufficient to assign ownership |

Report counts over the fixed inventory including unknowns. Distinguish essential
domain decisions from mechanical work. Track prevention by construction,
compile or model rejection, runtime guard, author test detection and escape.
Claim prevention only with a concrete counterexample rejected or an inspected
representation excluding it. An absent mistake alone proves nothing. Track
framework defects, operational costs and SDK engineering effort separately.

For a gap, reproduce the smallest failure, decide whether better discovery,
an existing mechanism or a new general capability addresses it, then qualify
the SDK independently. Recompare frozen starters and requirements with a
fresh control. Test the reserved transfer case without tuning. Publish neutral
and negative results. Retain application-level solutions when the mechanism
is domain-specific or the new abstraction adds more cost than it saves.

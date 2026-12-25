# Task graph

**What does the next developer inherit?** Each box represents a product request or the initial application. Follow an arrow to carry the application, data and previously revealed requirements into the next task. At a fork, each child starts from its own copy of the parent's checkpoint.

For example, a warehouse can ask for **cancellation** after a partial shipment. It can also ask for a **shippable quantity view** of that same order. The view starts with a partly shipped order. It does not inherit a cancellation endpoint or a cancelled order.

[Domain guide](../domain/DOMAIN.md) · [Obligation graph](OBLIGATION-GRAPH.md) · [Scoring](../scoring/README.md)

## Development paths

This diagram follows the [frozen v1 manifest](graph-v1.json). The [warehouse publication sequence](#warehouse-publication-after-v1) continues from the search cutover.

```mermaid
flowchart TD
  baseline[Existing fulfillment] --> partial-release[Release part of a held order]
  partial-release --> remainder[Cancel remainder] --> ranked[Rank eligible orders]
  ranked --> historical[Import history while picking] --> search-cutover[Publish to Elasticsearch]
  search-cutover --> reassignment[Review reassigned reservations] --> partner-reservation[Reserve with partner]
  partner-reservation --> payment[Authorize payment]
  partner-reservation --> expiry[Recover expired reservation]
  reassignment --> split[Split warehouses]
  reassignment --> explanations[Explain past decisions]
  reassignment --> analytics[Correct daily reports]
  search-cutover --> inherited-outbox[Review moves with inherited outbox]
  inherited-outbox --> warehouse-broker[Deliver through Kafka] --> cosmos-source[Move source to Cosmos]
  ranked --> predictive[Predict cutoff risk] --> optimization[Approve optimal picking plan]
  partial-release --> lifecycle-suite[Author lifecycle tests]
  partial-release --> dispatch-view[Publish shippable quantity] --> action-discovery[Discover actions via HTTP and MCP]
  action-discovery --> shipment-planner[Plan shipment] --> acknowledged-shipment[Recover acknowledged shipment]
```

For each product request, follow the links in the [task and obligation index](OBLIGATION-GRAPH.md#complete-v1-mapping).

The outbox branch changes the inherited delivery infrastructure while keeping the review behavior fixed. Only this branch has a merged Kafka continuation. [Retiring the local PostgreSQL replica](https://github.com/cohesivesystems/cohesive-evals/issues/144) is a subsequent experiment outside this revision. The lifecycle test and dispatch branches inherit the partially shipped fixture prepared **before** the cancellation request.

## Planned history and integration branches

These are development requests under [#327](https://github.com/cohesivesystems/cohesive-evals/issues/327). The two starting boxes refer to existing v1 checkpoints. Each range is a sequence of separate requests, revealed one at a time. The [branch guide](HISTORY-AND-INTEGRATIONS.md) gives the outcome and an independent check for each step.

```mermaid
flowchart TD
  remainder[Cancel remainder] --> A1[A1 Order audit history] --> A2[A2 Identify actor and origin]
  A2 --> H1[H1 Read a past revision] --> H2[H2 Recover current state] --> H3["H3–H5 Rebuild, evolve and simulate"]
  A2 --> I1[I1 Accept partner orders] --> I2["I2–I6 Ingest and recover"] --> I7[I7 Preserve operator overrides]
  I7 --> I8[I8 Report ingestion gaps]
  I8 --> C1[C1 Preserve warehouse assignments on amendment]
  C1 --> C2[C2 Explain and preview a blocked assignment]
  C2 --> C3[C3 Preview reservation routing and webhook recipients]
  C3 --> C4[C4 Deliver warehouse change notifications]
  C4 --> C5[C5 Transfer a reservation after a warehouse move]
  C5 --> C6[C6 Stop a pending reservation transfer]
  C6 --> C7[C7 Protect a warehouse move before transfer admission]
  I7 --> R1["I7.1 Release an override"] --> R2["I7.2 Choose a source per field"]
  R2 --> R3["I7.3 Explain decisions"] --> R4["I7.4 Expire proposals"]
  R4 --> R5["I7.5 Recompute existing orders"] --> R6["I7.6 Preview a policy"]
  remainder --> W1[W1 Notify on shipment] --> W2["W2–W5 Secure and deliver"] --> W6["W6–W9 Inspect, filter and replay"] --> W10["W10 Rebuild the internal shipment register silently"]
  partner-reservation[Reserve with partner] --> P1[P1 Route by warehouse] --> P2["P2–P4 Select and recover"] --> P5["P5–P7 Compare quotes and explain"]
```

Start with [audit history](https://github.com/cohesivesystems/cohesive-evals/issues/401), [webhooks](https://github.com/cohesivesystems/cohesive-evals/issues/405) or [provider selection](https://github.com/cohesivesystems/cohesive-evals/issues/404). After A2, fork separate copies for [historical recovery and event sourcing](https://github.com/cohesivesystems/cohesive-evals/issues/402) and [partner ingestion](https://github.com/cohesivesystems/cohesive-evals/issues/403). H2 includes an optional comparison with an explicit event-sourcing requirement.

Fork [field reconciliation](HISTORY-AND-INTEGRATIONS.md#field-reconciliation) and ingestion coverage (I8) from separate copies of I7. Neither depends on the other.

These paths have no v1 scores. Promote a request to a future manifest only after qualifying its parent, fixture, packet and grader.

## Warehouse publication after v1

```mermaid
flowchart TD
  search-cutover[Publish to Elasticsearch] --> incremental-publication[Bound reads for sparse warehouse corrections]
  incremental-publication --> online-quantity[Accept fractional quantities alongside whole-unit scanners]
  online-quantity --> publication-telemetry[Trace publication lag and retries]
```

[Incremental publication](../tasks/incremental-publication/README.md) requires complete pages, timely propagation and bounded reads. [Online quantity migration](../tasks/online-quantity/README.md) carries that budget through a mixed-writer upgrade. [Publication telemetry](../tasks/publication-telemetry/README.md) adds lag and retry observations. These three requests sit outside the frozen v1 score.

## Writing new task packets

Describe the product outcome, inherited infrastructure, data ownership and observable guarantees. Name a technology when it is already present or explicitly required. Leave open implementation choices to the author.

For the next revision of ranked picking, introduce the tables with: “The warehouse system owns the three PostgreSQL tables listed below and updates them independently of the fulfillment application. After a warehouse update commits, the pick-list endpoint must return the correct page within two seconds, including when the fulfillment application is already running.” Keep the table contracts, provisioning order, cutoff ordering and restart requirements. Omit the list of possible read implementations. Version the new packet across all conditions; use the original packet when repeating an existing comparison.

## How to run a path

1. Select a path and the conditions to compare. Conventional, Cohesive and Cohesive with semantic tools can follow the same requests. The condition determines the starting implementation and tools.
2. Reveal the current request, inherited contracts and applicable infrastructure constraints. Keep future requests, solutions and graders outside the participant workspace.
3. Save each condition's own application and data after the step. Recheck inherited behavior. A maintainer repair starts a separate trajectory.
4. At a fork, restore the parent checkpoint for each child. For example, payment and expiry both start from a partner reservation. Neither requires implementing its sibling.

This is product ancestry. The daily reporting request follows reassignment even though its development PR reused the payment harness. Within a task, the [obligation graph](OBLIGATION-GRAPH.md) determines which observed behaviors can earn credit independently.

## Version and source

The [v1 manifest](graph-v1.json) records one baseline and 22 requests at the [development checkpoint](https://github.com/cohesivesystems/cohesive-evals/commit/89d8361d06b482518cceee4a5680aaa3cbe7c4b2). Each task's `parent` points to its immediate predecessor. The baseline has no parent. The `request` and `grader` paths resolve under [full-stack](../tasks). The [original sequence](../tasks/sequence-v1.md) records the planned reveal order and SDK rewind rules. The [run contract](../tasks/run-contract-v1.md) specifies the starting fixtures.

# Benchmark layout

The [evaluation plan](EVALUATION-PLAN.md) describes how to sample tasks, measure invariant preservation and test proposed SDK improvements.

The [reset panel](RESET-PANEL.md) records the existing development tasks, offline
qualification checks and the conditions required before a fresh comparison.

| Family | Question | Start here |
|---|---|---|
| [Load Lifecycle](load-lifecycle/README.md) | Can a change preserve reservations, quantities and search results across loads? | [First obligations](load-lifecycle/obligations.md) |
| [Order fulfillment](order-fulfillment/README.md) | Can an author evolve a working application while preserving earlier obligations? | [Task graph](order-fulfillment/sequences/TASK-GRAPH.md) |
| [SDK discovery](sdk-discovery/README.md) | Can an author find and use the SDK for one business requirement? | [Fulfillment panel](sdk-discovery/domains/order-fulfillment/tasks) |
| [Relations](../relations/protocol.md) | Can an author change a data mapping correctly? | [Sequence](../relations/sequence) |

The [harness](../cohesive_evals/harness/README.md) supplies controllers, usage policies,
scheduling and Docker isolation. Experiment files select a design. A benchmark owns its
problem statements, fixture preparation, independent evaluators and scoring.

## Fulfillment

- [Domain](order-fulfillment/domain/DOMAIN.md) explains the business rules.
- [Tasks](order-fulfillment/tasks) contain the individual requests, graders and retained evidence.
  [Partial release](order-fulfillment/tasks/partial-release/task.md) is the first request.
- [Sequences](order-fulfillment/sequences) contain the graph, prerequisites and paths. In the v1
  manifest resolve request and grader names from the tasks directory. The first request also
  has its original driver alias so the archived manifest and input hashes remain valid.
- [Conditions](order-fulfillment/conditions) supply starting applications. Experiment-specific
  overlays, including Temporal .NET, stay with their original campaigns.
- The [fulfillment driver](order-fulfillment/tasks/driver) binds databases, services and
  checkpoint lifecycles. The [oracle contract](order-fulfillment/domain/oracle-v1.md) describes
  the two migrated transition rules. Other tasks keep their existing evaluators.

## Compatibility

Use canonical paths above for new work. The former cross-layer root, full-stack directory,
graph documents and nested discovery location have relative symlinks for filesystem users.
The Relations runner uses pinned Git tree selections and imports under relations, so its
physical directory stays at the repository root and benchmarks/relations links there.
Use a symlink-aware checkout. To reproduce an archived run, check out its recorded revision.
Path aliases cannot change the tree of an earlier Git commit.

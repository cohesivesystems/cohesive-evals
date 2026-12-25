# Recover an acknowledged shipment

Each arm inherited its own PostgreSQL warehouse and planning host. The three frozen author sessions exhausted their matched budget and returned 404 for the first invalid shipment, which requires 400. These submissions establish no relative authoring advantage. Their patches, usage, traces and first failures remain under `evidence/<arm>/session`. The application code below is a post-session development reference.

| | Conventional | Cohesive and Cohesive + MCP |
|---|---|---|
| Acceptance and polling | PostgreSQL request ledger with unique intent and operation IDs | Accepted-process API with typed receipt and native durable result polling |
| Shipping | A background worker claims a pending request. The existing Stateless order decision and terminal receipt commit in one transaction. | A typed process reads the order, calls the existing receipted Ship transition, and returns its outcome. The Durable Task service provider handles admission, replay and recovery. |
| Match across native arms | | Same application changes and SDK. Semantic MCP access differed during authoring. |

All three references passed two real host kills, eight concurrent duplicate submissions, stale and missing orders, identity conflicts, and a client that lost its receipt after the 202 status line. Each also passed 16 seeded request/retry combinations. The held order shipped exactly one unit. On each native host its stored observation version advanced from 4 to 5. The unrelated control stayed at 0 until its own concurrent submissions, then advanced to 1. On the conventional host, the grader checked the changed PostgreSQL tuple version and the exact remaining quantity.

The retained planner suite runs separately on a fresh restore. It exercises five inference faults, eight fuzz cases, a stale-plan race, real MCP tool calls and the published shippable view. The shipment Simulation/Assurance model explores six reachable states and 42 edges, runs 64 deterministic 32-action schedules, and detects a deliberate duplicate business effect across restart. That finite model verifies a single retained identity under its modeled faults. Real-store recovery and liveness within the 20-second deadline are graded separately.

The concurrent-delivery check exposed an intermittent 500 in the prior SDK when an earlier caller acquired the admission lock after a later caller. The SDK correction has two deterministic regressions. The failing host trace is retained in the code-only arm. [SDK fix](https://github.com/cohesivesystems/cohesive/pull/631) · [Published packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-38df5706)

To reproduce, restore the admitted source and feed identified in each checkpoint. Run `reference/build.py SOURCE OUTPUT ARM`, adding `--sdk-feed DIRECTORY` for the downloaded native packages. Run `verify_shipment.py OUTPUT evidence/ARM RESULT.json ARM` for recovery and repeat with `--retained-planner` for the inherited planning checks. Run `python -m unittest discover` here for the independent order oracle. For either native arm, run `../remainder/simulation.py OUTPUT RESULT.json --model ShipmentSimulation.cs`.

[Issue #136](https://github.com/cohesivesystems/cohesive-evals/issues/136) · [Frozen task](task.md)

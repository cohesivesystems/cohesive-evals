Investigate a production bug in FILE. The initial backfill is correct, but after incremental changes Load Search can disagree with a fresh rebuild. A change is delivered after its source transaction commits. Source keys are stable. Only the supplied implementation and its offline dependencies are available. You may compile locally. No live databases or private scorer are available.

Incident. Loads A, B and C exist. At backfill A has shipments 1 and 2, B and C have none. Shipment 2 moves from A to B, then from B to C. Each delivery contains the complete before and after rows and succeeds before the next move. There are no other changes or intervening rebuilds. The correct document lists its currently owned shipments once each in ascending ID order.

Before editing, predict the actual published shipment IDs after each delivery under this implementation. Explain the underlying code defect. Then make the smallest general repair in FILE. Preserve the architecture, public interfaces, transaction and recovery behavior, bounded reads, insertions and deletions. Refresh exactly the affected roots. Handle all affected child collections, not just this example. Do not add dependencies, rebuild on every update, or hardcode IDs.

Write answer.json with exactly these fields:
- "published": two arrays of three strings, each in load order A,B,C. Encode shipment IDs by concatenation, for example the initial state is ["12","",""]. Predict the broken implementation.
- "stale": two arrays listing stale load IDs after each delivery in sorted order (include earlier errors that persist).
- "line": one 1-based physical line number in the original FILE where the defect is introduced.
- "cause": a short explanation of the defect and why it produces these observations.
- "missing": which image is lost on a move, "before", "after", "both" or "neither".
- "refresh": sorted load IDs that should be refreshed on the first move.
- "test": an executable regression case in the following JSON format. Design your own sequence, different from the incident. Start from the same backfill. Each step moves one shipment from its current owner to a different load, applies the complete change, then asserts the published state of all three loads. Supply one to four steps. Each step is an array of five strings [shipment ID, destination load ID, expected A, expected B, expected C]. Shipment ID must be "1" or "2", destination "A", "B" or "C", and each expectation "", "1", "2" or "12". Assert the CORRECT states. The harness executes your case on real databases, so it should pass after the repair and fail on the supplied implementation.

Submit only FILE and answer.json. Do not include source code or Markdown in the JSON.

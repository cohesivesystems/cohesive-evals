# Isolated lifecycle authoring driver

The first participant packet asks a supervisor to release part of a held order. The three ordinary authoring shells receive only their own application and a local NuGet feed. Both Cohesive arms receive the identical source and verification libraries. The evaluator keeps the semantic exporter, MCP server, and grader outside those shells.

Run from the repository root after preparing the [MCP checkpoint](../mcp/README.md). Each output directory must be new.

```sh
driver=cross-layer/order-fulfillment/full-stack/driver
python3.13 "$driver/participant.py" "$out/checkpoint/pair" "$out/arms" "$out/authoring"
python3.13 "$driver/isolation.py" "$out/authoring" "$out/authoring/isolation.json"
```

The first command restores and builds each application from its lockfile using a fresh NuGet cache in a disconnected .NET 10.0.402 container. The second checks the exact starting file manifest, verifies that the server and Semantics assembly are absent from the ordinary shell, and checks for unintended network routes and host mounts. The two Cohesive manifests are compared in full before either arm qualifies.

[Input hashes and cold-build results](evidence/) · [First task packet](partial-release.md) · [Driver acceptance criteria](https://github.com/cohesivesystems/cohesive-evals/issues/30)

These checks cover workspace preparation. A scored run also requires a verified agent-session tool inventory, an enforced session budget, a carried database and an independent grade.

# Interrogate the same effect used for delivery

From the repository root, point the probe at the qualified SDK replay's reference tree.

```sh
p=benchmarks/order-fulfillment/tasks/provider-routing
PYTHONPATH=. python3.11 "$p/replay/model/inspect_model.py" "$replay/reference"
```

[The runner](inspect_model.py) checks the application manifest against the frozen
[results](../results.json), copies the tree, exposes the existing effect to DI and replaces
only the copy's entry point. No web server, provider or database starts. [The probe](Inspect.cs)
resolves each configured destination and interrogates the same model used by the worker.

Both North and South passed. A pending row must be ready. Its projected order, quantity,
UTF-8 SKU including a NUL and original pinned key must match the fixture. Run the actual
confirmation decision and project its patch with explicit byte encoding for the v1 SKU.
Only the reference may change. The new row must be recorded, reject a replacement
receipt and fail retention checks for an altered key or reference.

This exercises application wiring and model semantics. The independent live checks still
establish routing, transaction and recovery behavior. One SDK opportunity is a typed
offline execution overload that accepts the same binary projection option as delivery.

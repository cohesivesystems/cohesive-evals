# Compact Cohesive starter

For Process.Atomic and the full cancellation reference, use the
[inspectable Service](../../campaigns/atomic-04/README.md#replay), the
[declarative HTTP host](../../campaigns/atomic-03/README.md#replay), the
[prepared host](../../campaigns/atomic-02/README.md#replay) or the
[original binding](../../campaigns/atomic-01/README.md#replay). Each keeps
the reference code separate from both runnable participant fixtures.

For the historical cancellation study, use the [compact workspace builder](../../tasks/driver/command_inputs.py)
and [pinned example](../../campaigns/transfer-05/README.md#replay).
The normal dotnet/cohesive-compact application includes an executable
[shipping fixture](../../campaigns/transfer-04/fixture/) with Assurance,
Simulation and a disposable HTTP process. Run
`dotnet run --project tests/Fulfillment.Tests` with ConnectionStrings__Orders
pointing at a dedicated warehouse database.

The original starter.patch is the production overlay for the transfer-03
reference replay. The three-line placeholder runner is retained only for
historical qualification and explicit no-fixture controls.

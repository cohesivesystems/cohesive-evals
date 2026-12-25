# Cohesive quick lookup

Run the example with `sh brief.sh dotnet run --project DURABLE-EXAMPLE`. For application builds use `sh brief.sh dotnet build src/Fulfillment.Application -v:q`. The wrapper preserves exit status, prints up to 20 lines and 3,000 bytes, and retains the full log in /tmp.

- DURABLE-EXAMPLE/Program.cs registers the worker, binds the same authorization to the service and both endpoints, and checks different read and write permissions.
- DURABLE-EXAMPLE/Recovery.cs kills a process after a receipt and starts another. Run your own assertions against the supplied application DLL. Echo's cookie issuer belongs only to the sample.
- Keep the trusted principal intact. Register AddRequestOperationContext and use UseRequestOperationContext before UseAuthorization. AddFixedRequestIdentity can supply the isolated local demo identity before the host callback. Let the final trusted enricher set the effective caller. Never overwrite HttpContext.User with demo claims.
- For admission and result mapping see `sed -n '50,120p' docs/Cohesive.Adapters.DurableTask.*.md`. For trusted policies see `head -40 docs/Cohesive.Adapters.AspNet.*.md`.

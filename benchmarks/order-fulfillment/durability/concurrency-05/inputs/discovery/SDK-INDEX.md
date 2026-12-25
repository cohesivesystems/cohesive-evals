# Cohesive SDK quick lookup

Start with DURABLE-EXAMPLE/Program.cs. Lines 20–51 register the worker, policies and trusted caller context. Lines 53–77 define the accepted operation, response mapping and runtime binding. The remaining code exercises the host. Echo has no storage effects.

From the workspace root, read a single topic at a time.

```sh
# Prepared service, bounded admission and result polling
sed -n '50,120p' docs/Cohesive.Adapters.DurableTask.*.md
# ASP.NET accepted endpoint and DI-backed preparation
sed -n '503,550p' docs/Cohesive.Adapters.AspNet.*.md
# Trusted policies
sed -n '1,22p' docs/Cohesive.Adapters.AspNet.*.md
# Find the existing domain, repository bindings and completion logic
cd src/Fulfillment.Application
grep -nE 'public |internal ' FulfillmentDomain.cs RepositoryBindings.cs ProcessCompletion.cs | head -40
```

Keep full logs available locally and show a short tail by default. For example, from the root use

```sh
dotnet build src/Fulfillment.Application -v:q >/tmp/build.log 2>&1
status=$?
tail -20 /tmp/build.log
exit "$status"
```

For long-running services, redirect both streams to a file in /tmp and inspect targeted lines with grep. Increase the window when needed.

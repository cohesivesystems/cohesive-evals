# Accepted processes

See DURABLE-EXAMPLE/Program.cs for imports, signatures and a working host. Its Recovery.cs exercises an abrupt restart. Start from the supplied application declaration and repository bindings when adapting Echo to a stateful service.

## Registration before Build

- AddCohesiveDurableTaskServices registers the client and worker. Both use the same scheduler connection. The worker's maximumRetainedInstances applies to the process definition and authority, including completed identities. Omitting it selects unlimited retention. Keep the configured value stable across hosts.
- Declare distinct operations on Service.Define. Use Require for each capability, Run(process).ReturnAfterDurableAdmission() for admission and ReadResultOf(process) for polling. Use the same process definition throughout.
- Create the linked HTTP contract with AcceptedApi<TRequest, TResult, TReceipt>. The start and read operation names must match the declaration. Include the instanceId route placeholder. AcceptedProcessResponses.Receipt receives the result token and location. Configure missing, pending, invalid request, identity conflict, capacity, quota policy mismatch and terminal failure projections. Response mappings translate outcomes and do not configure retention.
- AddAcceptedProcessAuthorization(api, authorization) returns the endpoint policy resolver. Use the same IdentityServiceInvocationAuthorization instance for the runtime. The declared requirements apply to the final trusted operation context and selected scope. Never rewrite an authenticated principal. The ordinary demo can register AddFixedRequestIdentity before the host callback. The request middleware applies enrichers in registration order.

## Runtime and HTTP

- Run UseRequestOperationContext before UseAuthorization and after any authentication. The host supplies trusted caller information and denial handling. Echo's cookie code is local to the example.
- PrepareProcess takes the process definition and a repository resolver. See RepositoryBindings.Resolve for matching the required observation contracts. Echo's throwing resolver is only valid for a process without storage effects.
- Resolve DurableTaskServiceProcessProvider from the host and Bind the prepared process, API declaration, stable authority and authorization. MapServiceAcceptedProcess takes the API, runtime, intent binder, result projection and policy resolver.
- AcceptedProcessIntent.FromRequestId binds the stable request identity to the process input. Retries with the same input replay the receipt. Changed input conflicts even after a restart. A pending read does not dispatch work. The scheduler owns admission, dispatch, history and results.
- The projector receives the portable result value. Inspect the application's process output shape and existing completion projection. Distinguish a business outcome from an execution failure.

## Inspect and verify

Build with sh brief.sh dotnet build src/Fulfillment.Application -v:q. A missing namespace can hide an extension method. Compare the example's imports first. Use focused queries against the local package XML when a signature is unclear. For a package-specific guide, read README.md inside the corresponding package archive.

A recovery test is a separate executable. Exercise the supplied application DLL with its own data and the inherited database and scheduler. Verify results from the receipt after restart before any repeat submission. The example's message types and test identities belong to Echo.

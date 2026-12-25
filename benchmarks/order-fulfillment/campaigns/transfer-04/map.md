Application map

- In src/Fulfillment.Application, start with FulfillmentDomain.cs for entities, transition guards, effects and the fulfillment process. Contracts.cs defines the public records.
- FulfillmentBackend.cs connects repositories, storage preparation and HTTP routes. ShippingState.cs adapts shipping responses and validates input.
- FulfillmentPostgresMappings.cs describes physical columns. FulfillmentQueries.cs defines reads. RepositoryBindings.cs connects the process to repositories.
- Program.cs handles startup and seed arguments. OperationQueue.cs runs queued work.
- CONTRACT.md and schemas.json describe the wire contract. The test entry point is tests/Fulfillment.Tests/Program.cs. Offline NuGet packages are in packages/.

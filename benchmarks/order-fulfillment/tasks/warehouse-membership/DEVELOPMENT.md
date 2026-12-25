Build the application under src/Fulfillment.Application. Use normal .NET tooling for code and tests.
Refresh the semantic export after a model edit with dotnet run --project Development -- "$PWD".
The export describes the authored entity, transition, process and query definitions. HTTP behavior and storage guarantees require execution checks.

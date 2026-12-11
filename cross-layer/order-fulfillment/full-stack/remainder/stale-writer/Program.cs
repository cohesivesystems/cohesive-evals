using System.Net;
using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Identity;
using Cohesive.Prelude;
using Cohesive.Storage;
using Fulfillment.Application;
using Npgsql;

var domain = new FulfillmentDomain();
var mappings = new FulfillmentPostgresMappings(domain);
await using var database = NpgsqlDataSource.Create(Environment.GetEnvironmentVariable("ConnectionStrings__Orders")!);
var bindings = PostgresPersistenceBindings.Define(new("orders"), storage => storage.Entity(domain.Orders, mappings.Orders));
var orders = bindings.Bind(database, authority: "fulfillment").Repository(domain.Orders);
var context = OperationContext.Create().WithIdentityContext(FulfillmentDemoIdentity.Context);
var original = await orders.TryGet(context, "legacy", new(partitionKey: FulfillmentStoragePolicy.LocalPartition))
    ?? throw new InvalidOperationException("Missing carried order.");

using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(5) };
using var response = await client.PostAsync("http://127.0.0.1:5088/orders/legacy/cancel-remainder", null);
if (response.StatusCode != HttpStatusCode.OK)
    throw new InvalidOperationException($"Cancellation returned {response.StatusCode}.");

try
{
    await orders.Upsert(context, new EntityWriteRequest(original.Entity, original.ConcurrencyToken));
}
catch (ObservationConcurrencyConflictException)
{
    Console.WriteLine(await response.Content.ReadAsStringAsync());
    return 0;
}
// A distinct exit code lets the grader separate an accepted stale write from setup failures.
return 42;

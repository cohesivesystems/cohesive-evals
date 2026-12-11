using Cohesive.Adapters.Postgres;
using Fulfillment.Application;
using Npgsql;

// Exercise the application's own schema declaration using read-only PostgreSQL sessions.
var connection = new NpgsqlConnectionStringBuilder(Environment.GetEnvironmentVariable("ConnectionStrings__Orders"))
{
    Database = args.Single(), Options = "-c default_transaction_read_only=on"
};
await using var database = NpgsqlDataSource.Create(connection.ConnectionString);
var domain = new FulfillmentDomain();
var mappings = new FulfillmentPostgresMappings(domain);
var bindings = PostgresPersistenceBindings.Define(new("orders"), b => b
    .Entity(domain.Orders, mappings.Orders).Entity(domain.Reservations, mappings.Reservations)
    .Schema(configure: mappings.ConfigureOrderSchema));
try
{
    await bindings.ProductSchema!.ValidateAsync(database);
    Console.WriteLine("admitted");
    return 0;
}
catch (PostgresSchemaValidationException drift) when (drift.Column == "cancelled_units")
{
    Console.WriteLine(drift.Code);
    return 2;
}

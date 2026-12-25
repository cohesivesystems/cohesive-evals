using Cohesive.Adapters.Elastic;
using Cohesive.Adapters.Postgres;
using Elastic.Clients.Elasticsearch;
using Fulfillment.Application;
using Npgsql;

var builder = WebApplication.CreateBuilder(args);
var elastic = new ElasticsearchClient(new Uri(builder.Configuration["ElasticUrl"]
    ?? throw new InvalidOperationException("ElasticUrl is required.")));
var index = builder.Configuration["PageIndex"] ?? throw new InvalidOperationException("PageIndex is required.");
var store = new PageStore(elastic, index);

if (args.Contains("--publish"))
{
    await using var db = NpgsqlDataSource.Create(builder.Configuration.GetConnectionString("Orders")!);
    await Publisher.Build(db, store);
    return;
}

var indexing = builder.Configuration.GetValue<bool>("IndexWorker");
if (indexing)
{
    builder.Services.AddSingleton(_ => NpgsqlDataSource.Create(builder.Configuration.GetConnectionString("Orders")!));
    builder.Services.AddSingleton(sp =>
    {
        var host = Publisher.Host(sp.GetRequiredService<NpgsqlDataSource>(), new(elastic, index));
        return builder.Configuration.GetValue<bool>("IndexReplicatedWrites") ? host.IncludeReplicatedWrites() : host;
    });
    builder.Services.AddHostedService(sp => sp.GetRequiredService<PostgresPerInputIndex<Pick[]>>());
}

var app = builder.Build();
app.MapGet("/locations/{id}/pick-list", store.Read);
if (indexing)
{
    var worker = app.Services.GetRequiredService<PostgresPerInputIndex<Pick[]>>();
    app.MapGet("/backfill", worker.StatusAsync);
    app.MapPost("/backfill/{rate:int}", async (int rate, CancellationToken ct) =>
        rate is < 1 or > 1000 ? Results.BadRequest() :
        await worker.BeginAsync(rate, ct) ? Results.Accepted() : Results.Conflict());
    app.MapPut("/backfill/{rate:int}", async (int rate, CancellationToken ct) =>
        rate is < 0 or > 1000 ? Results.BadRequest() :
        await worker.SetRateAsync(rate, ct) ? Results.NoContent() : Results.Conflict());
}
await app.RunAsync();

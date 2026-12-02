using Elastic.Clients.Elasticsearch;
using Npgsql;

var builder = WebApplication.CreateBuilder(args);
var elastic = new ElasticsearchClient(new Uri(builder.Configuration["ElasticUrl"]
    ?? throw new InvalidOperationException("ElasticUrl is required.")));
var index = builder.Configuration["PageIndex"] ?? throw new InvalidOperationException("PageIndex is required.");
var target = new PageStore(elastic, index);
if (args.Contains("--publish"))
{
    await using var db = NpgsqlDataSource.Create(builder.Configuration.GetConnectionString("Orders")
        ?? throw new InvalidOperationException("Publication requires a source database."));
    await Publisher.Build(db, target);
    return;
}
IndexWorker? worker = null;
if (builder.Configuration.GetValue<bool>("IndexWorker"))
{
    var source = NpgsqlDataSource.Create(builder.Configuration.GetConnectionString("Orders")!);
    builder.Services.AddSingleton(_ => source);
    worker = new IndexWorker(source, elastic, index, Publisher.ForLocation(source));
    await worker.Initialize(CancellationToken.None);
    builder.Services.AddHostedService(_ => worker);
}
var app = builder.Build();
if (worker != null)
{
    app.MapGet("/backfill", worker.Status);
    app.MapPost("/backfill/{rate:int}", worker.Begin);
    app.MapPut("/backfill/{rate:int}", worker.SetRate);
}
app.MapGet("/locations/{id}/pick-list", target.Read);
await app.RunAsync();

internal sealed record Entry(string OrderId, int Priority);
internal sealed record PageDocument<TRow>(TRow[] Rows);

internal sealed class PageStore(ElasticsearchClient client, string index)
{
    public async Task Replace<TRow>(string location, TRow[] rows, CancellationToken ct)
    {
        var response = await client.IndexAsync(new PageDocument<TRow>(rows), i => i.Index(index).Id(location), ct);
        if (!response.IsValidResponse) throw new IOException(response.DebugInformation);
    }

    public async Task<IResult> Read(string id, CancellationToken ct)
    {
        var response = await client.GetAsync<PageDocument<Entry>>(index, id, ct);
        if (response.Found && response.Source is { } page) return Results.Ok(page.Rows);
        if (response.ApiCallDetails.HttpStatusCode == 404 && response.ElasticsearchServerError is null)
            return Results.Ok(Array.Empty<Entry>());
        return Results.StatusCode(StatusCodes.Status503ServiceUnavailable);
    }
}

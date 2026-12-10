using Fulfillment.Application;
using Elastic.Clients.Elasticsearch;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddSingleton(_ => Warehouse.Connect());
builder.Services.AddSingleton(new ElasticsearchClient(new Uri("http://127.0.0.1:9200")));
builder.Services.AddSingleton<SearchTarget>();
builder.Services.AddSingleton<Documents>();
builder.Services.AddSingleton<Publisher>();
builder.Services.AddSingleton<Consumers>();
builder.Services.AddSingleton<IHostedService>(sp => sp.GetRequiredService<Consumers>().Search);
builder.Services.AddSingleton<IHostedService>(sp => sp.GetRequiredService<Consumers>().Reviews);
var app = builder.Build();
string[] locations = ["A", "B", "H"];
app.MapGet("/locations/{id}/pick-list", async (string id, SearchTarget target, CancellationToken ct) =>
    (await target.Read(id, ct))?.Items ?? []);
app.MapGet("/fulfillment-reviews", (Documents source, CancellationToken ct) => source.Reviews(ct));
app.MapPost("/warehouse-consumers/{name}/{action}", (string name, string action, Consumers workers) =>
{
    var worker = name switch { "search" => workers.Search, "reviews" => workers.Reviews, _ => null };
    if (worker is null || action is not ("pause" or "resume")) return Results.NotFound();
    worker.Pause(action == "pause");
    return Results.Ok();
});
app.MapPost("/warehouse-publications", async (Publisher publisher, CancellationToken ct) =>
{
    await publisher.Refresh(locations, ct);
    return Results.Accepted();
});
await app.Services.GetRequiredService<Publisher>().Refresh(locations, app.Lifetime.ApplicationStopping);
await app.RunAsync();

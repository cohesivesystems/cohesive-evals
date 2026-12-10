using Fulfillment.Application;
using Elastic.Clients.Elasticsearch;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddSingleton(_ => Warehouse.Connect());
builder.Services.AddSingleton(new ElasticsearchClient(new Uri("http://127.0.0.1:9200")));
builder.Services.AddSingleton<SearchTarget>();
var app = builder.Build();
app.MapGet("/locations/{id}/pick-list", async (string id, SearchTarget target, CancellationToken ct) =>
    (await target.Read(id, ct))?.Items ?? []);
app.Run();

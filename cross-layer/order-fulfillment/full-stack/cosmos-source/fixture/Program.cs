using System.Net;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.Azure.Cosmos;

// This is the external warehouse writer, kept in the evaluator's isolated container.
var json = new JsonSerializerOptions(JsonSerializerDefaults.Web);
using var cosmos = new CosmosClient("https://localhost:59841",
    "C2y6yDjf5/R+ob0N8A7Cgv30VRDJIWEHLM+4QDU5DE2nQ9nDuVTqobD4b8mGGyPMbIZnqyMsEcaGQy67XIw/Jw==", new CosmosClientOptions
    {
        ConnectionMode = ConnectionMode.Gateway, LimitToEndpoint = true, UseSystemTextJsonSerializerWithOptions = json,
        HttpClientFactory = () => new HttpClient(new HttpClientHandler {
            ServerCertificateCustomValidationCallback = (request, _, _, errors) =>
                errors == System.Net.Security.SslPolicyErrors.None || request.RequestUri?.IsLoopback == true })
    });
var container = cosmos.GetContainer("warehouse", "dispatch");
if (args[0] == "seed")
{
    var database = (await cosmos.CreateDatabaseIfNotExistsAsync("warehouse")).Database;
    container = (await database.CreateContainerIfNotExistsAsync("dispatch","/partitionKey")).Container;
    var documents = JsonSerializer.Deserialize<Doc[]>(await Console.In.ReadToEndAsync(), json)!;
    foreach (var partition in documents.GroupBy(d => d.PartitionKey))
        foreach (var group in partition.Chunk(50))
        {
            var batch = container.CreateTransactionalBatch(new PartitionKey(partition.Key));
            foreach (var doc in group) batch.CreateItem(doc);
            using var response = await batch.ExecuteAsync();
            if (!response.IsSuccessStatusCode) throw new IOException($"Seed batch failed: {response.StatusCode} {response.ErrorMessage}");
        }
    Console.WriteLine(documents.Length);
    return;
}
if (args[0] == "snapshot")
{
    using var reader = container.GetItemQueryIterator<Doc>("SELECT c.id,c.partitionKey,c.kind,c.body FROM c");
    var documents = new List<Doc>();
    while (reader.HasMoreResults) documents.AddRange(await reader.ReadNextAsync());
    Console.WriteLine(JsonSerializer.Serialize(documents.OrderBy(x => x.PartitionKey,StringComparer.Ordinal)
        .ThenBy(x => x.Id,StringComparer.Ordinal), json));
    return;
}
var partitionKey = new PartitionKey(args[1]);
if (args[0] == "stock")
{
    var stock = await container.ReadItemAsync<Doc>("stock:" + args[2] + ":" + args[3], partitionKey);
    var corrected = (JsonObject)stock.Resource.Body.DeepClone();
    corrected["units"] = int.Parse(args[4]);
    var response = await container.ReplaceItemAsync(stock.Resource with { Body = corrected },
        stock.Resource.Id, partitionKey, new ItemRequestOptions { IfMatchEtag = stock.ETag });
    Console.WriteLine((int)response.StatusCode);
    return;
}
var row = await container.ReadItemAsync<Doc>("line:" + args[2],partitionKey);
if (args[0] == "read")
{
    Console.WriteLine(JsonSerializer.Serialize(new {image=row.Resource.Body,etag=row.ETag},json));
    return;
}
var next = (JsonObject)row.Resource.Body.DeepClone();
if (args[0] == "quantity") next["quantity"] = int.Parse(args[3]); else next["order_id"] = args[3];
string Parent(JsonObject image) => image["order_id"]!.GetValue<string>();
async Task<string> Location(string order)
{
    var assignment = await container.ReadItemAsync<Doc>("assignment:" + order, partitionKey);
    return assignment.Resource.Body["location"]!.GetValue<string>();
}
var locations = new[] {await Location(Parent(row.Resource.Body)), await Location(Parent(next))};
var number = long.Parse(args[4]);
var body = JsonSerializer.SerializeToNode(new {eventId=number,previousLine=row.Resource.Body,currentLine=next,
    locations=locations.Distinct().Order(StringComparer.Ordinal)},json)!.AsObject();
var change = new Doc("event:"+number,args[1],"event",body);
var batchWrite = container.CreateTransactionalBatch(partitionKey)
    .ReplaceItem(row.Resource.Id,row.Resource with {Body=next},new() {IfMatchEtag=args.Length>5 ? args[5] : row.ETag})
    .CreateItem(change);
if (args[0] == "abort") batchWrite.CreateItem(change);
using var result = await batchWrite.ExecuteAsync();
Console.WriteLine(JsonSerializer.Serialize(new {status=(int)result.StatusCode,results=result.Select(r=>(int)r.StatusCode),body},json));

record Doc(string Id,string PartitionKey,string Kind,JsonObject Body);

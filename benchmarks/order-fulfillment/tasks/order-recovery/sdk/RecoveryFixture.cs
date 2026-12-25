using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Azure.Cosmos;

namespace Fulfillment.Application;

// Grader only. Read physical documents independently of the recovery and audit APIs.
// Only hashes, counts and positions leave this disposable, offline container.
internal static class RecoveryFixture
{
    static string Digest(IEnumerable<string> rows) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(string.Join("\n", rows.Order(StringComparer.Ordinal)))));

    static string Contents(JsonElement row) => JsonSerializer.Serialize(row.EnumerateObject()
        .Where(p => !p.Name.StartsWith('_')).OrderBy(p => p.Name, StringComparer.Ordinal)
        .ToDictionary(p => p.Name, p => p.Value));

    public static async Task Run(string mode)
    {
        using var client = CosmosFixture.Connect();
        var store = CosmosFixture.Current(client);
        var pk = new PartitionKey(FulfillmentStoragePolicy.LocalPartition);
        using var pages = store.GetItemQueryIterator<JsonElement>("SELECT * FROM c",
            requestOptions: new QueryRequestOptions { PartitionKey = pk });
        var subjects = new List<string>();
        var other = new List<string>();
        var positions = new List<string>();
        string? middle = null;
        while (pages.HasMoreResults)
        {
            foreach (var row in await pages.ReadNextAsync())
            {
                var id = row.GetProperty("id").GetString();
                if (id is "order-legacy" or "order-sample")
                {
                    var contents = Contents(row);
                    if (!contents.Contains("private-", StringComparison.Ordinal))
                        throw new InvalidOperationException("Fixture lacks private state.");
                    subjects.Add(contents);
                    continue;
                }
                other.Add(id + "/" + row.GetProperty("_etag").GetString());
                if (!row.TryGetProperty("recoveryStream", out _)) continue;
                var subject = row.GetProperty("image").GetProperty("observationId").GetString();
                if (subject is not ("sample" or "legacy")) continue;
                var position = row.GetProperty("position").GetInt32();
                positions.Add($"{subject}/{position}");
                if (subject == "sample" && position == 2) middle = id;
            }
        }
        switch (mode)
        {
            case "lose":
                if (subjects.Count != 2) throw new InvalidOperationException("Expected two current documents.");
                using (var result = await store.CreateTransactionalBatch(pk)
                    .DeleteItem("order-legacy").DeleteItem("order-sample").ExecuteAsync())
                    if (!result.IsSuccessStatusCode) throw new InvalidOperationException("Loss injection failed.");
                break;
            case "gap":
                await store.DeleteItemAsync<object>(middle ?? throw new InvalidOperationException("Missing middle"), pk);
                break;
            case "state":
                Console.WriteLine(JsonSerializer.Serialize(new { count = subjects.Count, privateState = Digest(subjects),
                    other = Digest(other), positions = positions.Order(StringComparer.Ordinal) }));
                break;
            default: throw new ArgumentException("Unknown fixture command.");
        }
    }
}

using System.Security.Cryptography;
using System.Text;
using Microsoft.Azure.Cosmos;

namespace Fulfillment.Application;

// Evaluator only. Include every document, including audit, outbox and receipt records.
internal static class DocumentVersions
{
    public static async Task Print()
    {
        using var client = CosmosFixture.Connect();
        using var pages = CosmosFixture.Current(client).GetItemQueryIterator<string>(
            "SELECT VALUE c._etag FROM c", requestOptions: new QueryRequestOptions
            {
                PartitionKey = new PartitionKey(FulfillmentStoragePolicy.LocalPartition)
            });
        var versions = new List<string>();
        while (pages.HasMoreResults) versions.AddRange(await pages.ReadNextAsync());
        if (versions.Count == 0 || versions.Any(string.IsNullOrWhiteSpace))
            throw new InvalidOperationException("Missing document version evidence.");
        versions.Sort(StringComparer.Ordinal);
        var data = Encoding.UTF8.GetBytes(string.Join("\n", versions));
        Console.WriteLine(Convert.ToHexString(SHA256.HashData(data)));
    }
}

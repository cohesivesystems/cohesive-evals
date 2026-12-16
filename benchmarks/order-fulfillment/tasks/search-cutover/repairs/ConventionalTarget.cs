using Elastic.Clients.Elasticsearch;
namespace Fulfillment.Application;

public sealed class SearchTarget(ElasticsearchClient client)
{
    const string Alias = "warehouse-pick-pages";
    const string Index = Alias + "-g1";
    public async Task Ensure(CancellationToken ct)
    {
        if ((await client.Indices.ExistsAsync(Index,ct)).Exists) return;
        var result = await client.Indices.CreateAsync(Index,ct);
        if (!result.IsValidResponse && result.ElasticsearchServerError?.Error.Type!="resource_already_exists_exception")
            throw new InvalidOperationException(result.DebugInformation);
    }
    public async Task Write(string location, PickRow[] rows, CancellationToken ct)
    {
        var result=await client.IndexAsync(new WarehousePage(location,rows),o=>o.Index(Index).Id(location),ct);
        if (!result.IsValidResponse) throw new InvalidOperationException(result.DebugInformation);
    }
    public async Task Promote(CancellationToken ct)
    {
        var result=await client.Indices.UpdateAliasesAsync(o=>o.Actions(a=>a.Add(d=>d.Index(Index).Alias(Alias))),ct);
        if (!result.IsValidResponse || !result.Acknowledged) throw new InvalidOperationException(result.DebugInformation);
    }
    public async Task<WarehousePage?> Read(string location,CancellationToken ct)
    {
        var result=await client.GetAsync<WarehousePage>(Alias,location,ct);
        if (!result.Found && result.ApiCallDetails.HttpStatusCode==404 && result.ElasticsearchServerError is null) return null;
        if (!result.IsValidResponse || result.Source is null) throw new InvalidOperationException(result.DebugInformation);
        return result.Source;
    }
}

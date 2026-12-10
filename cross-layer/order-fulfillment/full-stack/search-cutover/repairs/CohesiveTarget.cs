using Cohesive.Adapters.Elastic;
using Cohesive.Storage.Materialization;
using Elastic.Clients.Elasticsearch;
namespace Fulfillment.Application;

public sealed class SearchTarget(ElasticsearchClient client)
{
    readonly ElasticPerInputDocuments<PickRow[],WarehousePage> target =
        new(client,"warehouse-pick-pages",static (id,rows)=>new(id,rows));
    static readonly MaterializationGenerationId Generation=new("g1");
    public Task Ensure(CancellationToken ct) => target.EnsureGenerationAsync(Generation,ct);
    public Task Write(string location, PickRow[] rows, CancellationToken ct) => target.ReplaceAsync(Generation,location,rows,ct);
    public Task Promote(CancellationToken ct) => target.PromoteAsync(null,Generation,ct);
    public Task<WarehousePage?> Read(string location,CancellationToken ct) => target.ReadAsync(location,ct);
}

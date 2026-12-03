using Cohesive.Adapters.Postgres;
using Cohesive.Transitions.Authoring;
using Npgsql;
namespace Fulfillment.Application;

public static class LineReplica
{
    sealed record Line(string Id, string OrderId, string Sku, int Quantity);
    static readonly DomainEntity<Line> Lines = new DomainModelBuilder().Entity<Line>("warehouse/line");
    static readonly PostgresEntityRepositoryMapping Mapping = PostgresEntityRepositoryMapping.For(Lines)
        .Table("public","picking_line").Identity(l => l.Id,"id").PartitionByIdentity()
        .Column(l => l.OrderId,"order_id").Column(l => l.Sku,"sku").Column(l => l.Quantity,"quantity").Build();
    static readonly PostgresReplicaWriter<Line> Writer = PostgresReplicaWriter<Line>.ForIdentityPartition(Lines, Mapping);

    public static Task Apply(NpgsqlTransaction tx, LineDelivery item, SourceLine? line, CancellationToken ct) =>
        line is null ? Writer.DeleteAsync(tx, item.Key, ct) :
            Writer.UpsertAsync(tx, new Line(line.Id, line.OrderId, line.Sku, line.Quantity), ct);
}

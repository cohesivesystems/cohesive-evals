using Cohesive.Adapters.Postgres;
using Cohesive.Transitions.Authoring;
using Npgsql;

namespace Fulfillment.Application;

public static class LineReplica
{
    static readonly PostgresReplicaWriter<SourceLine> Writer = PostgresEntityRepositoryMapping
        .For(new DomainModelBuilder().Entity<SourceLine>("warehouse/line"))
        .Table("public", "picking_line")
        .Identity(line => line.Id, "id").PartitionByIdentity()
        .Column(line => line.OrderId, "order_id")
        .Column(line => line.Sku, "sku")
        .Column(line => line.Quantity, "quantity")
        .BuildReplicaWriter();

    public static Task Apply(NpgsqlTransaction tx, LineDelivery item, SourceLine? line, CancellationToken ct) =>
        line is null ? Writer.DeleteAsync(tx, item.Key, ct) : Writer.UpsertAsync(tx, line, ct);
}

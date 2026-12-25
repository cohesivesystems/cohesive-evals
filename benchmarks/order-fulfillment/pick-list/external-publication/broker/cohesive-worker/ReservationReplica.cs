using Cohesive.Adapters.Postgres;
using Fulfillment.Application;
using Npgsql;

internal sealed class ReservationReplica
{
    const string Partition = FulfillmentStoragePolicy.LocalPartition;
    readonly PostgresReplicaWriter<Reservation> writer;

    public ReservationReplica()
    {
        var domain = new FulfillmentDomain();
        writer = new(domain.Reservations, new FulfillmentPostgresMappings(domain).Reservations, Partition);
    }

    public Task ApplyAsync(NpgsqlTransaction tx, LineChange change) =>
        change.After is { } line
            ? writer.UpsertAsync(tx, new Reservation(line.Id, Partition, line.OrderId, line.Sku, line.Quantity))
            : writer.DeleteAsync(tx, change.DeletedId);
}

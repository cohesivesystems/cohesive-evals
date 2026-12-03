using Cohesive.Adapters.Elastic;
using Cohesive.Adapters.Postgres;
using Fulfillment.Application;
using Npgsql;

internal static class Publisher
{
    public static PostgresPerInputIndex<Pick[]> Host(NpgsqlDataSource db, ElasticPerInputPages<Pick> target)
    {
        var pages = PickListPublication.Define().PrepareIndex(
            PickList.Prepare(db), ct => PickListPublication.Locations(db, ct), target);
        return new PostgresPerInputIndex<Pick[]>(db, pages)
            .Watch<LocationStock>(new("public", "pick_stock"))
            .Fixed<WarehouseOrder>()
            .WatchThrough<ReservationLine, WarehouseOrder>(new("public", "cohesive_reservations"), new("public", "pick_orders"));
    }

    public static Task Build(NpgsqlDataSource source, PageStore target) =>
        PickListPublication.Prepare(source, target.Replace).RebuildAsync();
}

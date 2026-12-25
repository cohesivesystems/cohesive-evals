using System.Globalization;
using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Relations.Execution;
using Npgsql;

namespace Fulfillment.Application;

public static class ReviewReader
{
    sealed record Move(long Id, string LineId, string PreviousOrderId, string OrderId);
    sealed record Recorded(long Id);

    public static ReadReviews Prepare(NpgsqlDataSource db)
    {
        var q = RelationQuery.Expression();
        var reviews = q.Source<Move>().Join(q.Source<Recorded>(), (m,r) => m.Id == r.Id)
            .Select((m,r) => new Move(m.Id,m.LineId,m.PreviousOrderId,m.OrderId))
            .OrderBy(m => m.Id).AsOrdered().BuildArrayQuery(new("warehouse/reviews"),new("WarehouseReviews"));
        var mappings = PostgresPersistenceBindings.Define(new("warehouse"), p =>
        {
            var key = new PostgresRelationQueryColumnOptions(ordering: PostgresRelationQueryOrderingCapability.Exact |
                PostgresRelationQueryOrderingCapability.StableUnique);
            p.ReadTable<Move>("warehouse_moves", t => t.Identity(m => m.Id,key));
            p.ReadTable<Recorded>("warehouse_reviews", t => t.Identity(r => r.Id,key));
        });
        var reader = mappings.Bind(db,"warehouse").Query(reviews, Array.MaxLength, long.MaxValue);
        return async ct => (await reader.ReadAsync(ct)).Select(m => new ReviewItem(
            m.Id.ToString(CultureInfo.InvariantCulture), m.LineId, m.PreviousOrderId, m.OrderId)).ToArray();
    }
}

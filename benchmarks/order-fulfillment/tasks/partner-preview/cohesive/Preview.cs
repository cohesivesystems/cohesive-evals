using Cohesive.Storage;

namespace Fulfillment.Application;

internal static partial class DeliveryPolicy
{
    static void MapPreview(WebApplication app, IEntityAuditReader reader)
    {
        PreviewRoute.Map(app, async (ids, revisions, instant, ct) =>
        {
            var cuts = new List<ReconciliationSnapshot>(ids.Length);
            for (int i = 0; i < ids.Length; ++i)
            {
                var cut = await ReconciliationSnapshot.ReadAsync(reader, FulfillmentStoragePolicy.LocalPartition,
                    ids[i], revisions[i], cancellationToken: ct);
                if (cut is null) return Results.NotFound();
                cuts.Add(cut);
            }
            var impact = Dates.Preview(Proposed.Rule, instant, cuts);
            if (impact.Rows.Any(row => row.Before.Rule != Preferred.Rule)) return Results.Conflict();
            return Results.Ok(new { warehouse = "north", impact });
        });
    }
}

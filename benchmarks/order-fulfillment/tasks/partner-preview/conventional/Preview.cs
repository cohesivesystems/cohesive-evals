using Npgsql;
using NpgsqlTypes;

namespace Fulfillment.Application;

internal static partial class DeliveryPolicy
{
    sealed record Facts(int Revision, string Policy, string Service, long Issued, string Requested,
        string Owner, string Planned, string Partner, int? PlanRevision, int? PartnerRevision, Decision Note)
    {
        public Decision Decide(long now, string rule) =>
            Date(Requested, Owner, Planned, Partner, Service, Issued, now, rule, PlanRevision, PartnerRevision);
    }

    static async Task<Facts?> Read(NpgsqlDataSource database, string id, int? at, CancellationToken ct)
    {
        await using var query = database.CreateCommand("""
            SELECT revision, requested_ship_date, protected_by, plan_date, partner_date,
                   plan_date_revision, partner_date_revision, delivery_note, plan_note,
                   partner_note_revision, plan_note_revision, service_class, issued_at, date_policy
            FROM delivery_history WHERE order_id=$1 AND ($2 IS NULL OR revision=$2)
            ORDER BY revision DESC LIMIT 1
            """);
        query.Parameters.AddWithValue(id);
        query.Parameters.AddWithValue(NpgsqlDbType.Integer, (object?)at ?? DBNull.Value);
        await using var row = await query.ExecuteReaderAsync(ct);
        if (!await row.ReadAsync(ct)) return null;
        int? Version(int index) => row.GetInt32(index) is var n && n > 0 ? n : null;
        return new(row.GetInt32(0), row.GetString(13), row.GetString(11), row.GetInt64(12),
            row.GetString(1), row.GetString(2), row.GetString(3), row.GetString(4), Version(5), Version(6),
            Note(row.GetString(7), row.GetString(8), Version(9), Version(10)));
    }

    sealed record Comparison(string Id, int Revision, Decision Before, Decision After)
    {
        public bool ValueChanged => Before.Winner?.Value != After.Winner?.Value;
        public bool SourceChanged => Before.Winner?.Source != After.Winner?.Source ||
                                     Before.Winner?.Actor != After.Winner?.Actor;
    }

    static void MapPreview(WebApplication app, NpgsqlDataSource database)
    {
        PreviewRoute.Map(app, async (ids, revisions, instant, ct) =>
        {
            var rows = new List<Comparison>(ids.Length);
            var now = instant.ToUnixTimeSeconds();
            for (int i = 0; i < ids.Length; ++i)
            {
                var facts = await Read(database, ids[i], revisions[i], ct);
                if (facts is null) return Results.NotFound();
                if (facts.Policy != PartnerFirst) return Results.Conflict();
                rows.Add(new(ids[i], facts.Revision, facts.Decide(now, facts.Policy), facts.Decide(now, Proposed)));
            }
            var impact = new
            {
                proposedRule = Proposed, asOf = instant, rows,
                affected = rows.Count(r => r.ValueChanged || r.SourceChanged),
                valueChanges = rows.Count(r => r.ValueChanged),
                sourceChanges = rows.Count(r => r.SourceChanged)
            };
            return Results.Ok(new { warehouse = "north", impact });
        });
    }
}

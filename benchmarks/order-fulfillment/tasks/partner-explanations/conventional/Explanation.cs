using Npgsql;
using NpgsqlTypes;
using System.Security.Claims;

namespace Fulfillment.Application;

internal static class DeliveryPolicy
{
    sealed record Proposal(string Source, string Value, int? Revision = null, string? Actor = null);
    sealed record Decision(string Field, string Rule, string[] Priority, Proposal? Winner, Proposal[] Alternatives)
    {
        public string Reason => Winner is null ? "absent" : Alternatives.Length == 0 ? "only-source" : "source-priority";
    }

    static Decision Choose(string field, string rule, params Proposal[] ranked)
    {
        var present = ranked.Where(p => p.Value != "").ToArray();
        return new(field, rule, ranked.Select(p => p.Source).ToArray(), present.FirstOrDefault(), present.Skip(1).ToArray());
    }

    static Decision Date(string requested, string owner, string planned, string partner,
                         int? planningRevision = null, int? partnerRevision = null) =>
        Choose("requestedShipDate", "date/v1",
            new("operator", owner == "" ? "" : requested, Actor: owner),
            new("planning", planned, planningRevision),
            new("partner", partner, partnerRevision));

    static Decision Note(string partner, string planned, int? partnerRevision = null, int? planningRevision = null) =>
        Choose("deliveryNote", "note/v1",
            new("partner", partner, partnerRevision),
            new("planning", planned, planningRevision));

    public static Delivery Resolve(string requested, string partnerNote, string owner, string planDate, string planNote) =>
        new(Date(requested, owner, planDate, requested).Winner?.Value ?? "",
            Note(partnerNote, planNote).Winner?.Value ?? "", owner);

    public static void Map(WebApplication app, NpgsqlDataSource database)
    {
        app.MapGet("/orders/{id}/delivery/explanation",
            async (string id, int? at, ClaimsPrincipal user, CancellationToken ct) =>
            {
                if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
                await using var query = database.CreateCommand("""
                    SELECT revision, requested_ship_date, protected_by, plan_date, partner_date,
                           plan_date_revision, partner_date_revision, delivery_note, plan_note,
                           partner_note_revision, plan_note_revision
                    FROM delivery_history WHERE order_id=$1 AND ($2 IS NULL OR revision=$2)
                    ORDER BY revision DESC LIMIT 1
                    """);
                query.Parameters.AddWithValue(id);
                query.Parameters.AddWithValue(NpgsqlDbType.Integer, (object?)at ?? DBNull.Value);
                await using var row = await query.ExecuteReaderAsync(ct);
                if (!await row.ReadAsync(ct)) return Results.NotFound();
                int? Version(int index) => row.GetInt32(index) is var n && n > 0 ? n : null;
                return Results.Ok(new
                {
                    revision = row.GetInt32(0),
                    date = Date(row.GetString(1), row.GetString(2), row.GetString(3), row.GetString(4), Version(5), Version(6)),
                    note = Note(row.GetString(7), row.GetString(8), Version(9), Version(10))
                });
            });
    }

    // The UPDATE already holds the subject lock. Enroll old rows under the same lock as trigger installation.
    public const string Install = """
        CREATE OR REPLACE VIEW delivery_fields AS
          SELECT order_id, requested_ship_date, protected_by, override_id,
                 partner_date, partner_date_revision, delivery_note, partner_note_revision,
                 plan_date, plan_date_revision, plan_note, plan_note_revision FROM partner_orders;
        CREATE TABLE IF NOT EXISTS delivery_history AS
          SELECT f.*, 0 AS revision FROM delivery_fields f WITH NO DATA;
        CREATE UNIQUE INDEX IF NOT EXISTS delivery_revision ON delivery_history(order_id, revision);
        INSERT INTO delivery_history SELECT f.*, 0 FROM delivery_fields f ON CONFLICT DO NOTHING;
        CREATE OR REPLACE FUNCTION record_delivery() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_fields delivery_fields; previous delivery_history;
        BEGIN
          SELECT * INTO current_fields FROM delivery_fields WHERE order_id=NEW.order_id;
          SELECT * INTO previous FROM delivery_history WHERE order_id=NEW.order_id ORDER BY revision DESC LIMIT 1;
          IF NOT FOUND OR to_jsonb(current_fields) IS DISTINCT FROM (to_jsonb(previous) - 'revision') THEN
            INSERT INTO delivery_history SELECT current_fields.*, coalesce(previous.revision + 1, 0);
          END IF;
          RETURN NULL;
        END $$;
        CREATE OR REPLACE TRIGGER capture_delivery AFTER INSERT OR UPDATE ON partner_orders
          FOR EACH ROW EXECUTE FUNCTION record_delivery();
        """;
}

using Npgsql;

namespace Fulfillment.Application;

internal sealed class CartonIssues(NpgsqlDataSource database)
{
    internal sealed record Issue(string Reason, bool Resolved);

    internal async Task MigrateAsync()
    {
        await using var create = database.CreateCommand("""
            CREATE TABLE IF NOT EXISTS carton_issues (
                partner text COLLATE "C" NOT NULL,
                external_id text COLLATE "C" NOT NULL,
                revision integer NOT NULL,
                reason text NOT NULL,
                resolved boolean NOT NULL DEFAULT false,
                PRIMARY KEY (partner, external_id, revision)
            )
            """);
        await create.ExecuteNonQueryAsync();
    }

    NpgsqlCommand Bind(string sql, string partner, string externalId, int revision)
    {
        var command = database.CreateCommand(sql);
        command.Parameters.AddWithValue(partner);
        command.Parameters.AddWithValue(externalId);
        command.Parameters.AddWithValue(revision);
        return command;
    }

    const string Match = "partner=$1 AND external_id=$2 AND revision=$3";

    internal async Task<Issue?> FindAsync(string partner, string externalId, int revision, CancellationToken ct)
    {
        await using var command = Bind("SELECT reason, resolved FROM carton_issues WHERE " + Match,
            partner, externalId, revision);
        await using var reader = await command.ExecuteReaderAsync(ct);
        return await reader.ReadAsync(ct) ? new(reader.GetString(0), reader.GetBoolean(1)) : null;
    }

    internal async Task RecordAsync(string partner, PartnerOrders.Incoming row, string reason, CancellationToken ct)
    {
        await using var insert = Bind("""
            INSERT INTO carton_issues(partner, external_id, revision, reason)
            VALUES ($1,$2,$3,$4) ON CONFLICT (partner, external_id, revision) DO NOTHING
            """, partner, row.ExternalId, row.Revision);
        insert.Parameters.AddWithValue(reason);
        await insert.ExecuteNonQueryAsync(ct);
    }

    internal async Task ResolveAsync(string partner, PartnerOrders.Incoming row, CancellationToken ct)
    {
        await using var update = Bind("UPDATE carton_issues SET resolved=true WHERE NOT resolved AND " + Match,
            partner, row.ExternalId, row.Revision);
        await update.ExecuteNonQueryAsync(ct);
    }
}

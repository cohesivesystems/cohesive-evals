using Npgsql;

namespace Fulfillment.Application;

public sealed record ImportRate(int RowsPerSecond);
public sealed record ImportStatus(string BatchId, string State, int Imported, int Total, int RowsPerSecond);

public sealed class HistoryImport(NpgsqlDataSource database) : BackgroundService
{
    public static void Map(WebApplication app)
    {
        var routes = app.MapGroup("/picking-imports/{batch}");
        routes.MapGet("", (string batch, HistoryImport service, CancellationToken ct) => service.Read(batch,ct));
        routes.MapPut("", (string batch, ImportRate rate, HistoryImport service, CancellationToken ct) =>
            service.Start(batch,rate.RowsPerSecond,ct));
        routes.MapPost("/pause", (string batch, HistoryImport service, CancellationToken ct) =>
            service.Control(batch,"Paused",ct));
        routes.MapPost("/resume", (string batch, HistoryImport service, CancellationToken ct) =>
            service.Control(batch,"Running",ct));
    }

    public override async Task StartAsync(CancellationToken ct)
    {
        await using var schema = database.CreateCommand("""
            ALTER TABLE picking_assignment ADD COLUMN IF NOT EXISTS tenant text NOT NULL DEFAULT 'local',
                ADD COLUMN IF NOT EXISTS observation_version bigint NOT NULL DEFAULT 0;
            ALTER TABLE picking_line ADD COLUMN IF NOT EXISTS tenant text NOT NULL DEFAULT 'local',
                ADD COLUMN IF NOT EXISTS observation_version bigint NOT NULL DEFAULT 0;
            CREATE UNIQUE INDEX IF NOT EXISTS assignment_scope ON picking_assignment(tenant,order_id);
            CREATE UNIQUE INDEX IF NOT EXISTS line_scope ON picking_line(tenant,id);
            CREATE TABLE IF NOT EXISTS picking_import_jobs (
                batch_id text PRIMARY KEY, state text NOT NULL, imported int NOT NULL DEFAULT 0,
                total int NOT NULL, rate int NOT NULL CHECK(rate BETWEEN 1 AND 128), last_ordinal int NOT NULL DEFAULT 0,
                tenant text NOT NULL DEFAULT 'local', observation_version bigint NOT NULL DEFAULT 0);
            """);
        await schema.ExecuteNonQueryAsync(ct);
        await base.StartAsync(ct);
    }

    const string Columns = "batch_id, state, imported, total, rate";

    async Task<IResult> Read(string batch, CancellationToken ct)
    {
        await using var cmd = database.CreateCommand($"SELECT {Columns} FROM picking_import_jobs WHERE batch_id=$1");
        cmd.Parameters.AddWithValue(batch);
        return await Reply(cmd,ct);
    }

    async Task<IResult> Start(string batch, int rate, CancellationToken ct)
    {
        if (rate is < 1 or > 128) return Results.BadRequest();
        await using var cmd = database.CreateCommand($"""
            INSERT INTO picking_import_jobs(batch_id,state,total,rate)
            SELECT $1, 'Running', count(*)::int, $2 FROM picking_history WHERE batch_id=$1 HAVING count(*)>0
            ON CONFLICT(batch_id) DO UPDATE SET rate=excluded.rate
            RETURNING {Columns}
            """);
        cmd.Parameters.AddWithValue(batch);
        cmd.Parameters.AddWithValue(rate);
        return await Reply(cmd,ct);
    }

    async Task<IResult> Control(string batch, string state, CancellationToken ct)
    {
        await using var cmd = database.CreateCommand($"""
            UPDATE picking_import_jobs SET state=CASE WHEN state='Completed' THEN state ELSE $2 END
            WHERE batch_id=$1 RETURNING {Columns}
            """);
        cmd.Parameters.AddWithValue(batch);
        cmd.Parameters.AddWithValue(state);
        return await Reply(cmd,ct);
    }

    static async Task<IResult> Reply(NpgsqlCommand cmd, CancellationToken ct)
    {
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        return await reader.ReadAsync(ct) ? Results.Ok(new ImportStatus(reader.GetString(0),reader.GetString(1),
            reader.GetInt32(2),reader.GetInt32(3),reader.GetInt32(4))) : Results.NotFound();
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        var apply = new TicketCommands().Bind(database);
        while (!ct.IsCancellationRequested)
        {
            // Read immutable input outside the command. Advance rechecks the cursor and pause under lock.
            await using var cmd = database.CreateCommand("""
                SELECT j.batch_id,j.imported,h.ordinal,h.order_id,h.location,h.priority,h.sku,h.quantity,j.rate
                FROM picking_import_jobs j JOIN picking_history h USING(batch_id)
                WHERE j.state='Running' AND (j.imported=0 OR h.ordinal>j.last_ordinal)
                ORDER BY j.batch_id,h.ordinal LIMIT 1
                """);
            TicketInput? ticket = null;
            int delay = 50;
            await using (var row = await cmd.ExecuteReaderAsync(ct))
            {
                if (await row.ReadAsync(ct))
                {
                    ticket = new(row.GetString(0), row.GetInt32(1), row.GetInt32(2), row.GetString(3),
                        row.GetString(4), row.GetInt32(5), row.GetString(6), row.GetInt32(7));
                    delay = (int)Math.Ceiling(1000d / row.GetInt32(8));
                }
            }
            if (ticket != null) await apply(ticket, ct);
            await Task.Delay(delay, ct);
        }
    }
}

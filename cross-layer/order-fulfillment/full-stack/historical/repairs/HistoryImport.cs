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
            CREATE TABLE IF NOT EXISTS picking_import_jobs (
                batch_id text PRIMARY KEY, state text NOT NULL, imported int NOT NULL DEFAULT 0,
                total int NOT NULL, rate int NOT NULL CHECK(rate BETWEEN 1 AND 128), last_ordinal int,
                due_at timestamptz NOT NULL DEFAULT now());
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
        while (!ct.IsCancellationRequested)
        {
            await using var cmd = database.CreateCommand("""
                WITH job AS MATERIALIZED (
                    SELECT * FROM picking_import_jobs WHERE state='Running' AND due_at <= clock_timestamp()
                    ORDER BY due_at,batch_id LIMIT 1 FOR UPDATE SKIP LOCKED
                ), tickets AS MATERIALIZED (
                    SELECT h.* FROM job j JOIN picking_history h USING(batch_id)
                    WHERE j.last_ordinal IS NULL OR h.ordinal>j.last_ordinal
                    ORDER BY h.ordinal LIMIT (SELECT greatest(1,rate/8) FROM job)
                ), assignments AS (
                    INSERT INTO picking_assignment SELECT order_id,location,priority FROM tickets
                ), lines AS (
                    INSERT INTO picking_line SELECT order_id,order_id,sku,quantity FROM tickets
                ), progress AS (
                    SELECT count(*)::int AS n,max(ordinal) AS last_ordinal FROM tickets
                )
                UPDATE picking_import_jobs j SET imported=j.imported+p.n, last_ordinal=p.last_ordinal,
                    state=CASE WHEN j.imported+p.n=j.total THEN 'Completed' ELSE 'Running' END,
                    due_at=clock_timestamp()+interval '1 second'*p.n/j.rate
                FROM job,progress p WHERE j.batch_id=job.batch_id AND p.n>0
                """);
            await cmd.ExecuteNonQueryAsync(ct);
            await Task.Delay(10,ct);
        }
    }
}

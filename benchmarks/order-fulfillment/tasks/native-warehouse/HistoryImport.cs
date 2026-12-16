using Cohesive.Adapters.Postgres.Services;
using Npgsql;

namespace Fulfillment.Application;

public sealed record ImportRate(int RowsPerSecond);

public static class HistoryImport
{
    public static async Task MapAsync(WebApplication app)
    {
        // Only the application knows the warehouse's existing primary keys and external writers.
        var database = app.Services.GetRequiredService<NpgsqlDataSource>();
        await using var schema = database.CreateCommand("""
            ALTER TABLE picking_assignment ADD COLUMN IF NOT EXISTS tenant text NOT NULL DEFAULT 'local',
                ADD COLUMN IF NOT EXISTS observation_version bigint NOT NULL DEFAULT 0;
            ALTER TABLE picking_line ADD COLUMN IF NOT EXISTS tenant text NOT NULL DEFAULT 'local',
                ADD COLUMN IF NOT EXISTS observation_version bigint NOT NULL DEFAULT 0;
            CREATE UNIQUE INDEX IF NOT EXISTS assignment_scope ON picking_assignment(tenant,order_id);
            CREATE UNIQUE INDEX IF NOT EXISTS line_scope ON picking_line(tenant,id);
            """);
        await schema.ExecuteNonQueryAsync();

        var jobs = app.Services.GetRequiredService<PostgresStagedImport<TicketInput>>();
        var routes = app.MapGroup("/picking-imports/{batch}");
        routes.MapGet("", async (string batch, CancellationToken ct) => Reply(await jobs.StatusAsync(batch, ct)));
        routes.MapPut("", async (string batch, ImportRate rate, CancellationToken ct) =>
            rate.RowsPerSecond < 1 || rate.RowsPerSecond > jobs.MaximumRate
                ? Results.BadRequest()
                : Reply(await jobs.StartOrUpdateAsync(batch, rate.RowsPerSecond, ct)));
        routes.MapPost("/pause", async (string batch, CancellationToken ct) =>
            Reply(await jobs.SetPausedAsync(batch, true, ct)));
        routes.MapPost("/resume", async (string batch, CancellationToken ct) =>
            Reply(await jobs.SetPausedAsync(batch, false, ct)));
    }

    static IResult Reply(StagedImportStatus? status) => status == null ? Results.NotFound() : Results.Ok(status);
}

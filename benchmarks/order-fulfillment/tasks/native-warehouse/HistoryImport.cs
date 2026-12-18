using Cohesive.Adapters.AspNet.Services;
using Npgsql;

namespace Fulfillment.Application;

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

        app.MapImport<TicketInput>("/picking-imports/{batch}");
    }
}

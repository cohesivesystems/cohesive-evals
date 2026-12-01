using Microsoft.EntityFrameworkCore;

namespace Fulfillment.Application;

internal static class PlanCapture
{
    internal static async Task Run(string connection, bool explain)
    {
        var options = new DbContextOptionsBuilder<PickContext>().UseNpgsql(connection).Options;
        await using var db = new PickContext(options);
        await using var command = PickList.Page(db, "L00").CreateDbCommand();
        if (!explain)
        {
            Console.WriteLine(command.CommandText);
            return;
        }
        command.CommandText = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + command.CommandText;
        await db.Database.OpenConnectionAsync();
        Console.WriteLine(await command.ExecuteScalarAsync());
    }
}

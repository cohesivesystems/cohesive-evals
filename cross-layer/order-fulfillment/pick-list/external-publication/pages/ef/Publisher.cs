using Fulfillment.Application;
using Microsoft.EntityFrameworkCore;
using Npgsql;

internal static class Publisher
{
    public static Func<string, PageStore, CancellationToken, Task> ForLocation(NpgsqlDataSource source)
    {
        var options = new DbContextOptionsBuilder<PickContext>().UseNpgsql(source).Options;
        return async (key, store, ct) =>
        {
            await using var db = new PickContext(options);
            await store.Replace(key, await PickList.Page(db, key).ToArrayAsync(ct), ct);
        };
    }

    public static async Task Build(NpgsqlDataSource source, PageStore target)
    {
        var options = new DbContextOptionsBuilder<PickContext>().UseNpgsql(source).Options;
        await using var db = new PickContext(options);
        var keys = await db.Orders.Select(o => o.Location).Distinct().ToListAsync();
        foreach (var location in keys)
        {
            var rows = await PickList.Page(db, location).ToArrayAsync();
            await target.Replace(location, rows, default);
        }
    }
}

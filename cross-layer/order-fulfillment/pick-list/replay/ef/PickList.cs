using Microsoft.EntityFrameworkCore;
using Npgsql;

namespace Fulfillment.Application;

public static class PickList
{
    internal sealed record Row(string OrderId, int Priority);

    internal static IQueryable<Row> Page(PickContext db, string location) =>
        db.Orders.Where(o => o.Location == location && o.Status == "Packed" && !o.Held
            && db.Lines.Any(l => l.OrderId == o.Id)
            && db.Lines.Where(l => l.OrderId == o.Id)
                .GroupBy(l => l.Sku)
                .All(g => g.Sum(l => (long)l.Quantity) <=
                    (db.Stock.Where(s => s.Location == o.Location && s.Sku == g.Key)
                        .Select(s => (int?)s.Units).FirstOrDefault() ?? 0)))
            .OrderByDescending(o => o.Priority)
            .ThenBy(o => EF.Functions.Collate(o.Id, "C"))
            .Select(o => new Row(o.Id, o.Priority))
            .Take(50);

    internal static async Task MapPickList(this WebApplication app)
    {
        var data = app.Services.GetRequiredService<NpgsqlDataSource>();
        await using var migration = data.CreateCommand(await File.ReadAllTextAsync(
            Path.Combine(AppContext.BaseDirectory, "pick-schema.sql")));
        await migration.ExecuteNonQueryAsync();
        app.MapGet("/locations/{id}/pick-list", (string id, PickContext db, CancellationToken ct) =>
            Page(db, id).ToListAsync(ct));
    }
}

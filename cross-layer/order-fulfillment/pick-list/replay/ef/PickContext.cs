using System.ComponentModel.DataAnnotations.Schema;
using Microsoft.EntityFrameworkCore;

namespace Fulfillment.Application;

internal sealed record PickOrder(
    [property: Column("id")] string Id,
    [property: Column("location")] string Location,
    [property: Column("priority")] int Priority,
    [property: Column("warehouse_status")] string Status,
    [property: Column("held")] bool Held);

internal sealed record PickLine(
    [property: Column("order_id")] string OrderId,
    [property: Column("sku")] string Sku,
    [property: Column("quantity")] int Quantity);

internal sealed record StockLevel(
    [property: Column("location")] string Location,
    [property: Column("sku")] string Sku,
    [property: Column("units")] int Units);

internal sealed class PickContext(DbContextOptions<PickContext> options) : DbContext(options)
{
    public DbSet<PickOrder> Orders => Set<PickOrder>();
    public DbSet<PickLine> Lines => Set<PickLine>();
    public DbSet<StockLevel> Stock => Set<StockLevel>();

    protected override void OnModelCreating(ModelBuilder model)
    {
        model.Entity<PickOrder>().ToView("pick_orders").HasKey(o => o.Id);
        model.Entity<PickLine>().ToView("pick_lines").HasNoKey();
        model.Entity<StockLevel>().ToTable("pick_stock").HasKey(s => new { s.Location, s.Sku });
    }
}

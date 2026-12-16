record Stock(string Id, string Tenant, int Available, int Revision);
record Order(string Id, string Tenant, string Sku, int Quantity, string Status);
record Request(string Id, string Sku, int Quantity, int Expected);
enum Outcome { Placed, Replay, Missing, Rejected, Conflict, Stale }

interface IStore
{
    Task<Stock?> ReadStock(string sku);
    Task<Order?> ReadOrder(string id);
    Task<Outcome> Commit(Request input);
}

using System.Text.Json;
using System.Text.Json.Nodes;
using MongoDB.Driver;
using Npgsql;

// A second process has no in-memory documents. Replace the source namespace
// only in its own disposable fixture after the last clean delivery.
static class Reopen
{
    public static async Task<bool> Check(NpgsqlConnection admin, NpgsqlDataSource live,
        NpgsqlDataSource operators, IMongoDatabase empty, Probe probe)
    {
        await using var hide = new NpgsqlCommand("""
            create schema hidden;
            alter table loads set schema hidden;
            alter table stops set schema hidden;
            alter table customers set schema hidden;
            alter table carriers set schema hidden;
            alter table equipment set schema hidden;
            alter table equipment_types set schema hidden;
            alter table shipments set schema hidden;
            alter table dispatch_notes set schema hidden;
            alter table tracking_events set schema hidden;
            """, admin);
        await hide.ExecuteNonQueryAsync();
        await using var sql = await live.OpenConnectionAsync();
#if ROUTES
        const string main = "main";
        var route = new RouteSearch(sql, empty, "routes", 2, operators);
#else
        const string main = "wide";
#endif
        var search = new Search(sql, empty, main, 2, operators);
        await using var query = new NpgsqlCommand(
            "select name,root,body::text from observed where last_root is null and name in ($1,'routes')", admin);
        query.Parameters.AddWithValue(main);
        await using var rows = await query.ExecuteReaderAsync();
        int count = 0;
        while (await rows.ReadAsync())
        {
            var key = rows.GetString(1);
            JsonNode? actual;
#if ROUTES
            if (rows.GetString(0) == "routes")
                actual = JsonSerializer.SerializeToNode(await route.GetAsync(key));
            else
#endif
                actual = JsonSerializer.SerializeToNode(await search.GetAsync(key));
            if (!JsonNode.DeepEquals(actual, JsonNode.Parse(rows.GetString(2)))) return false;
            count++;
        }
        return count > 0 && probe.Collections.Count == 0 && probe.Unknown.Count == 0;
    }
}

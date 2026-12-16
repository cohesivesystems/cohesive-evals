using Cohesive.Adapters.Elastic;
using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Sql;
using Cohesive.Relations.Execution;
using Cohesive.Storage.Materialization;
using Elastic.Clients.Elasticsearch;
using Npgsql;
using System.Runtime.CompilerServices;

namespace Fulfillment.Application;

public static partial class PickList
{
    public sealed record Page(string Location, Entry[] Items);

    static Entry[] Rank(Entry[] rows) => rows.OrderByDescending(x => x.Priority)
        .ThenBy(x => x.OrderId, StringComparer.Ordinal).Take(50).ToArray();

    public sealed class Publication
    {
        readonly NpgsqlDataSource db;
        readonly IRelationQueryReader<string, Entry[]> current;
        readonly ElasticPerInputDocuments<Entry[], Page> target;
        public PostgresPerInputIndex<Entry[]> Index { get; }
        volatile bool active;

        public Publication(NpgsqlDataSource db)
        {
            this.db = db;
            current = Warehouse.Bind(db, authority: "orders").Query(Eligible, maximumRows: 1144,
                maximumBytes: 1144L * ((1L << 30) + sizeof(int)));
            target = new(new ElasticsearchClient(new Uri("http://127.0.0.1:9200")), "warehouse-pick-pages",
                static (location, rows) => new Page(location, Rank(rows)));
            var binding = Materialization.DefinePerInput(new("warehouse/picks"), Eligible)
                .Route<Stock>(s => s.Location)
                .PrepareIndex(current, Locations, target);
            Index = new PostgresPerInputIndex<Entry[]>(db, binding)
                .Watch<Ticket>(new("public", "picking_assignment"))
                .Watch<Stock>(new("public", "picking_stock"))
                .WatchThroughMutable<Line, Ticket>(new("public", "picking_line"), "order_id", "order_id",
                    new SqlQualifiedTable("public", "cohesive_orders"))
                .PublishOnDemand(e => e is ElasticMaterializationTransportException { Retryable: true }
                    or NpgsqlException { IsTransient: true }, TimeSpan.FromMilliseconds(100));
        }

        async IAsyncEnumerable<string> Locations([EnumeratorCancellation] CancellationToken ct)
        {
            await using var cmd = db.CreateCommand("SELECT DISTINCT location FROM picking_assignment ORDER BY location");
            await using var rows = await cmd.ExecuteReaderAsync(ct);
            while (await rows.ReadAsync(ct)) yield return rows.GetString(0);
        }

        // Promotion is monotone. Once observed, serving pages must never consult PostgreSQL again.
        public async Task<bool> Active(CancellationToken ct)
        {
            if (!active && (await Index.StatusAsync(ct)).Active > 0) active = true;
            return active;
        }

        public async Task<Entry[]> Read(string location, CancellationToken ct) =>
            await Active(ct) ? (await target.ReadAsync(location, ct))?.Items ?? []
                             : Rank(await current.ReadAsync(location, ct));
    }

    public static void MapPickList(this WebApplication app)
    {
        app.MapGet("/locations/{id}/pick-list", (string id, Publication pages, CancellationToken ct) =>
            pages.Read(id, ct));
        app.MapPost("/warehouse-publications", async (Publication pages, CancellationToken ct) =>
        {
            await pages.Index.RequestPublicationAsync(ct);
            return Results.StatusCode(202);
        });
        app.MapGet("/warehouse-publications", async (Publication pages, CancellationToken ct) =>
            new { state = await pages.Active(ct) ? "Active" : "Building" });
    }
}

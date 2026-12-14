using Cohesive.Adapters.Postgres;
using Cohesive.Relations.Authoring;
using Cohesive.Transitions.Authoring;
using Npgsql;

record Header(string Id, string Tenant, int Number);
record Line(string Id, string Tenant, string OrderId, int Units);
record Note(string Id, string Tenant, string OrderId);
record Bin(string Id, string Tenant, string OrderId, string LineId);
record Item(string Id, int Units);
record Comment(string Id);
record Basket(string Id, IReadOnlyList<Item> Lines);
record Detail(string Id, IReadOnlyList<Item> Lines, IReadOnlyList<Comment> Notes);
record Pick(Item Line, string[] Bins);
record Packed(string Id, Pick[] Lines, IReadOnlyList<Comment> Notes);
record Stock(string Id, string Tenant, int Units);

sealed class Reads
{
    public readonly PostgresPersistenceRegistration Storage;
    public readonly DomainEntity<Stock> Inventory;
    readonly PostgresQueryReader<string, Basket?> basket;
    readonly PostgresQueryReader<string, Detail?> detail;
    readonly PostgresQueryReader<string, Bin[]> bins;
    readonly PostgresQueryReader<int, Header[]> page;
    readonly NpgsqlDataSource db;

    public Reads(NpgsqlDataSource db)
    {
        this.db = db;
        var domain = new DomainModelBuilder();
        var orders = domain.Entity<Header>("bench/order");
        var lines = domain.Entity<Line>("bench/line");
        var notes = domain.Entity<Note>("bench/note");
        var picks = domain.Entity<Bin>("bench/bin");
        Inventory = domain.Entity<Stock>("bench/stock");
        var owner = lines.References(row => row.OrderId, orders);
        var author = notes.References(row => row.OrderId, orders);
        Storage = PostgresPersistenceBindings.Define(new("bench"), b =>
        {
            b.Entity(orders, PostgresEntityRepositoryMapping.For(orders).Table("public", "orders")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant").Column(x => x.Number, "number").Build());
            b.Entity(lines, PostgresEntityRepositoryMapping.For(lines).Table("public", "lines")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant").Column(x => x.OrderId, "order_id")
                .Column(x => x.Units, "units").Build());
            b.Entity(notes, PostgresEntityRepositoryMapping.For(notes).Table("public", "notes")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant").Column(x => x.OrderId, "order_id").Build());
            b.Entity(picks, PostgresEntityRepositoryMapping.For(picks).Table("public", "bins")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant").Column(x => x.OrderId, "order_id")
                .Column(x => x.LineId, "line_id").Build());
            b.Entity(Inventory, PostgresEntityRepositoryMapping.For(Inventory).Table("public", "stock")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant").Column(x => x.Units, "units").Build());
        }).Bind(db, "bench");

        var simple = new QueryModelBuilder().WithInput<string>("id").SingleOrDefault<Basket>("basket", (q, id, result) =>
        {
            var root = q.Source(orders).Where(x => x.Id == id.Value && x.Tenant == "local");
            var children = root.TraverseInverse(owner);
            return result.From(children).Key(root, x => x.Id, x => x.Id)
                .Collection(x => x.Lines, children, x => x.Id, x => x.Id,
                    c => c.Field(x => x.Units, children, x => x.Units));
        });
        basket = Storage.Query(simple, 64, 65536);
        var query = new QueryModelBuilder().WithInput<string>("id").SingleOrDefault<Detail>("details", (q, id, result) =>
        {
            var root = q.Source(orders).Where(x => x.Id == id.Value && x.Tenant == "local");
            var children = root.TraverseInverse(owner);
            var comments = q.TraverseInverse(children.Node, root.Binding, author);
            return result.From(comments).Key(root, x => x.Id, x => x.Id)
                .Collection(x => x.Lines, children, x => x.Id, x => x.Id,
                    c => c.Field(x => x.Units, children, x => x.Units))
                .Collection(x => x.Notes, comments, x => x.Id, x => x.Id, _ => { });
        });
        detail = Storage.Query(query, 64, 65536);
        var byOrder = new QueryModelBuilder().WithInput<string>("id").Array("bins", (q, id) =>
            q.Source(picks).Where(x => x.OrderId == id.Value && x.Tenant == "local")
                .Select(x => new Bin(x.Id, x.Tenant, x.OrderId, x.LineId)));
        bins = Storage.Query(byOrder, 64, 65536);
        var authoring = RelationQuery.Expression();
        var cursor = authoring.Parameter<int>("cursor");
        var ordered = authoring.Source<Header>().Where(x => x.Tenant == "local" && x.Number > cursor.Value)
            .Select(x => new Header(x.Id, x.Tenant, x.Number))
            .OrderBy(x => x.Number).Take(8).BuildArrayQuery(new("page"), new("Page"), cursor);
        var pages = PostgresPersistenceBindings.Define(new("pages"), b =>
            b.ReadTable<Header>("orders", t => t.Identity(x => x.Number,
                new(ordering: PostgresRelationQueryOrderingCapability.Exact |
                    PostgresRelationQueryOrderingCapability.StableUnique))
                .Column(x => x.Tenant, new(textSemantics: new("C", PostgresRelationQueryTextEqualitySemantics.Ordinal)))));
        page = pages.Bind(db, "bench").Query(ordered, 8, 65536);
    }

    public object Strategies => new { basket = basket.HasCompiledProjection, detail = detail.HasCompiledProjection, bins = bins.HasCompiledProjection, page = page.HasCompiledProjection };

    public async Task<Basket?> BasketById(bool sdk, string id)
    {
        if (sdk) return await basket.ReadAsync(id);
        await using var cmd = db.CreateCommand("""
            SELECT o.id,l.id,l.units FROM orders o LEFT JOIN lines l ON l.order_id=o.id
            WHERE o.tenant='local' AND o.id=$1
            """);
        cmd.Parameters.AddWithValue(id);
        await using var reader = await cmd.ExecuteReaderAsync();
        var lines = new List<Item>();
        string? key = null;
        while (await reader.ReadAsync())
        {
            key = reader.GetString(0);
            if (!reader.IsDBNull(1)) lines.Add(new(reader.GetString(1), reader.GetInt32(2)));
        }
        lines.Sort((x, y) => string.CompareOrdinal(x.Id, y.Id));
        return key == null ? null : new(key, lines);
    }

    public async Task<Detail?> Details(bool sdk, string id)
    {
        if (sdk) return await detail.ReadAsync(id);
        await using var cmd = db.CreateCommand("""
            SELECT o.id,l.id,l.units,n.id FROM orders o
            LEFT JOIN lines l ON l.order_id=o.id
            LEFT JOIN notes n ON n.order_id=o.id
            WHERE o.tenant='local' AND o.id=$1
            """);
        cmd.Parameters.AddWithValue(id);
        await using var reader = await cmd.ExecuteReaderAsync();
        var lines = new Dictionary<string, Item>();
        var comments = new Dictionary<string, Comment>();
        string? key = null;
        while (await reader.ReadAsync())
        {
            key = reader.GetString(0);
            if (!reader.IsDBNull(1))
            {
                string line = reader.GetString(1);
                lines.TryAdd(line, new(line, reader.GetInt32(2)));
            }
            if (!reader.IsDBNull(3))
            {
                string note = reader.GetString(3);
                comments.TryAdd(note, new(note));
            }
        }
        return key == null ? null : new(key, lines.Values.OrderBy(x => x.Id, StringComparer.Ordinal).ToArray(),
            comments.Values.OrderBy(x => x.Id, StringComparer.Ordinal).ToArray());
    }

    async Task<Bin[]> Bins(bool sdk, string id)
    {
        if (sdk) return await bins.ReadAsync(id);
        await using var cmd = db.CreateCommand("SELECT id,tenant,order_id,line_id FROM bins WHERE order_id=$1 AND tenant='local'");
        cmd.Parameters.AddWithValue(id);
        await using var reader = await cmd.ExecuteReaderAsync();
        var values = new List<Bin>();
        while (await reader.ReadAsync())
            values.Add(new(reader.GetString(0), reader.GetString(1), reader.GetString(2), reader.GetString(3)));
        return values.ToArray();
    }

    // Both readers assemble a third level with one additional set query over immutable input.
    public async Task<Packed> PackedOrder(bool sdk, string id)
    {
        var value = await Details(sdk, id) ?? throw new InvalidDataException("Missing order");
        var grouped = (await Bins(sdk, id)).ToLookup(x => x.LineId, x => x.Id);
        return new(value.Id, value.Lines.Select(line =>
            new Pick(line, grouped[line.Id].Order(StringComparer.Ordinal).ToArray())).ToArray(), value.Notes);
    }

    public async Task<Header[]> Page(bool sdk, int after)
    {
        if (sdk) return await page.ReadAsync(after);
        await using var cmd = db.CreateCommand("SELECT id,tenant,number FROM orders WHERE tenant='local' AND number>$1 ORDER BY number LIMIT 8");
        cmd.Parameters.AddWithValue(after);
        await using var reader = await cmd.ExecuteReaderAsync();
        var values = new List<Header>();
        while (await reader.ReadAsync())
            values.Add(new(reader.GetString(0), reader.GetString(1), reader.GetInt32(2)));
        return values.ToArray();
    }
}

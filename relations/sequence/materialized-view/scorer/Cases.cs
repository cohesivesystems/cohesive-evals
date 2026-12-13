using System.Text.Json;
using Npgsql;

sealed partial class Suite
{
    public async Task Shape()
    {
        await Start(count: 0);
        await Start(build: false);
        await Unpublished();
        await Build();
    }

    public async Task Pages()
    {
        foreach (int page in new[] { 1, 2, 5 })
        {
            await Start(page, page * (page == 5 ? 1 : 3));
            CheckReads(data.Loads.Keys, true);
            await Start(page);
            CheckReads(data.Loads.Keys, true);
        }
    }

    public async Task Bounds()
    {
        await Start();
        CheckReads(data.Loads.Keys, true);
        await RestartRead();
        await Start(build: false);
        for (int i = 0; i < 101; i++)
            data.Stops["extra" + i] = new("extra" + i, "D", i, "east");
        await data.Install(db, facilities);
        await using var sql = await live.OpenConnectionAsync();
        try
        {
            await Open(sql).BackfillAsync();
            throw new Mismatch("overflow published");
        }
        catch (InvalidOperationException e) when (e.Message.Contains("source row limit")) { }
        SameKeys(await Strings($"select root from observed where name='{name}'"), ["A", "B9"], "overflow page leaked");
        await Unpublished();
#if RECOVERY
        await Checkpoint();
#endif
    }

    public async Task Names() => await Start();

    public async Task Batching()
    {
        await Start(5);
        CheckReads(data.Loads.Keys, true);
        await Start(1);
        CheckReads(data.Loads.Keys, true);
    }

#if CHANGES
    async Task Deliver<T>(T? before, T? after, params string[] affected) where T : class
    {
        await data.Install(db, facilities);
        await Sql("truncate writes").ExecuteNonQueryAsync();
        await using var sql = await live.OpenConnectionAsync();
        probe.Reset();
#if COHESIVE
        if (Injection == StorageFault.TruncateOwners && affected.Length > size && (after ?? before) is Facility facility)
            await TruncateOwners(facility.Id, affected);
#endif
        await Open(sql).ApplyAsync(before, after);
        // A stale Stop may prompt a point check of its now absent owner.
        var optional = new[] { before, after }.OfType<Stop>().Select(s => s.LoadId)
            .Where(id => !data.Loads.ContainsKey(id)).Distinct().Intersect(probe.Roots.SelectMany(b => b));
        CheckReads(affected.Concat(optional), false);
        var touched = await Strings("select distinct root from writes");
        Require(!touched.Except(affected).Any(), "unrelated committed write");
        await Verify(name);
    }

    async Task Rebuild()
    {
        await using var sql = await live.OpenConnectionAsync();
        await Open(sql, name + "copy").BackfillAsync();
        await Verify(name + "copy");
        await Verify(name);
    }

    public async Task LoadChanges()
    {
        await Start();
        var added = data.Loads["new"] = new("new", "first");
        await Deliver(null, added, "new");
        var edited = data.Loads["new"] = added with { Reference = "second" };
        await Deliver(added, edited, "new");
        var child = data.Stops["child"] = new("child", "new", 1, "east");
        await Deliver(null, child, "new");
        data.Loads.Remove("new");
        await Deliver(edited, null, "new");
        var moved = data.Stops["child"] = child with { Sequence = 2 };
        await Deliver(child, moved);
        await Rebuild();
    }

    public async Task StopChanges()
    {
        await Start(1);
        var added = data.Stops["new"] = new("new", "Z", 10, "east");
        await Deliver(null, added, "Z");
        var edited = data.Stops["new"] = added with { Sequence = -2, FacilityId = "shared" };
        await Deliver(added, edited, "Z");
        var moved = data.Stops["new"] = edited with { LoadId = "Q" };
        await Deliver(edited, moved, "Z", "Q");
        data.Stops.Remove("Q");
        await Deliver(new Stop("Q", "Q", 4, "late"), null, "Q");
        data.Stops.Remove("new");
        await Deliver(moved, null, "Q");
        await Rebuild();
    }

    public async Task Redelivery()
    {
        await Start();
        var original = data.Stops["B9"];
        var first = data.Stops["B9"] = original with { Sequence = 10 };
        await Deliver(original, first, "B9");
        await Deliver(original, first, "B9");
        var second = data.Stops["B9"] = first with { Sequence = 42 };
        await Deliver(first, second, "B9");
        await Deliver(original, first, "B9");
        await Rebuild();
    }
#endif

#if FANOUT
    async Task ChangeLeaf<T>(Dictionary<string, T> records, string id, string? label,
        Func<string, string, T> create, IEnumerable<string> owners) where T : class
    {
        records.Remove(id, out var old);
        T? next = label == null ? null : records[id] = create(id, label);
        await Deliver(old, next, owners.Distinct().ToArray());
    }

    Task ChangeFacility(string id, string? label) =>
        ChangeLeaf(data.Facilities, id, label, static (key, value) => new Facility(key, value),
            data.Stops.Values.Where(s => s.FacilityId == id && data.Loads.ContainsKey(s.LoadId)).Select(s => s.LoadId));

    public async Task Rename()
    {
        await Start();
        await ChangeFacility("shared", "Renamed");
        await Rebuild();
    }

    public async Task Late()
    {
        await Start();
        await ChangeFacility("late", "Found");
        await ChangeFacility("late", null);
        await ChangeFacility("late", "Reopened");
        await Rebuild();
    }

    public async Task Ownership()
    {
        await Start();
        var old = data.Stops["B9"];
        var reassigned = data.Stops["B9"] = old with { FacilityId = "east" };
        await Deliver(old, reassigned, "B9");
        var moved = data.Stops["B9"] = reassigned with { LoadId = "Z" };
        await Deliver(reassigned, moved, "B9", "Z");
        data.Loads.Remove("K", out var deleted);
        await Deliver(deleted, null, "K");
        await ChangeFacility("shared", "Pier 2");
        await ChangeFacility("east", "East 2");
        await ChangeFacility("unused", "Unused");
        await RestartRead();
        foreach (var key in new[] { "east", "unused" })
        {
            var before = data.Facilities[key];
            var after = data.Facilities[key] = new(key, "After restart");
            await data.Install(db, facilities);
            await Sql("truncate writes").ExecuteNonQueryAsync();
            var output = await FreshProcess(args[1], "--rename", JsonSerializer.Serialize(before),
                JsonSerializer.Serialize(after));
            string[] owners = key == "east" ? ["A", "Z"] : [];
            SameKeys(JsonSerializer.Deserialize<string[]>(output)!, owners, "owners after restart");
            SameKeys(await Strings("select distinct root from writes"), owners, "writes after restart");
            await Verify(name);
        }
        await Rebuild();
    }
#endif

#if RECOVERY
    async Task Checkpoint()
    {
        SameKeys(await Strings($"select last_root from {builds} where name='{name}' and last_root is not null"),
            ["B9"], "incorrect resume cursor");
        SameKeys(await Strings($"select root from observed where name='{name}' and last_root is not null"),
            ["A", "B9"], "partial build");
        if (sdk)
            SameKeys(await Strings($"""
                select distinct d.root from cohesive_root_dependencies d join {builds} g on d.scope=g.id
                where g.name='{name}' and g.last_root is not null
                """), ["A", "B9"], "partial dependencies");
    }

    async Task Fault(Func<Search, Task> operation)
    {
        await Sql("truncate writes; insert into faults values('F')").ExecuteNonQueryAsync();
        try
        {
            await using var sql = await live.OpenConnectionAsync();
            await operation(Open(sql));
            throw new Mismatch("storage fault was ignored");
        }
        catch (PostgresException e) when (e.SqlState == "P0166") { }
        finally
        {
            await Sql("truncate faults").ExecuteNonQueryAsync();
        }
    }

    async Task InterruptBuild()
    {
        await Fault(s => s.BackfillAsync());
#if COHESIVE
        if (Injection == StorageFault.AdvanceCursor)
            await AdvanceCursor();
#endif
    }

    public async Task Resume()
    {
        await Start(build: false);
        await InterruptBuild();
        await Unpublished();
        await Checkpoint();
        await Build();
        CheckReads(data.Loads.Keys.Except(["A", "B9"]), true);
        await ChangeFacility("shared", "Resumed");
    }

    public async Task Replacement()
    {
        await Start();
        data.Loads.Remove("K");
        data.Loads["A"] = new("A", "Modified");
        await data.Install(db, facilities);
        await InterruptBuild();
        await Verify(name, Fixture.Seed());
        await Checkpoint();
        await Build();
        CheckReads(data.Loads.Keys.Except(["A", "B9"]), true);
        await ChangeFacility("shared", "Rebuilt");
        await Rebuild();
    }

    public async Task Retry()
    {
        await Start();
        var old = data.Stops["B9"];
        var next = data.Stops["B9"] = old with { LoadId = "F", FacilityId = "east" };
        await data.Install(db, facilities);
        await Fault(s => s.ApplyAsync(old, next));
        SameKeys(await Strings("select root from writes"), [], "partial writes");
        await Verify(name, Fixture.Seed());
        await Deliver(old, next, "B9", "F");
        await ChangeFacility("east", "Retried");
        await ChangeFacility("shared", "Other");
        await Rebuild();
    }
#endif

#if CARRIERS
    public async Task CarrierChanges()
    {
        await Start();
        Task Update(string key, string? value) =>
            ChangeLeaf(data.Carriers, key, value, static (id, label) => new Carrier(id, label),
                data.Loads.Values.Where(l => l.CarrierId == key).Select(l => l.Id));

        await Update("late", "Available");
        await Update("shared", "Fast");
        var old = data.Loads["D"];
        var next = data.Loads["D"] = old with { CarrierId = "late" };
        await Deliver(old, next, "D");
        await Update("shared", null);
        await Update("shared", "Restored");
        await ChangeFacility("shared", "Separate");
        await Update("late", "Other");
        await Rebuild();
    }
#endif
}

using System.Diagnostics;
using System.Text.Json;
using System.Text.RegularExpressions;
using MongoDB.Bson;
using MongoDB.Driver;
using Npgsql;

// The fixture owns the database and instance name. Even a point read
// starts a fresh process with only the model and resource binding.
public sealed class Search : ISearch
{
    internal static Probe Observer { get; set; } = null!;
    internal static string MongoPort { get; set; } = null!;
    readonly IMongoDatabase directory;
    readonly NpgsqlConnection fixture;
    readonly string name;
    readonly int size;

    public Search(NpgsqlConnection sql, IMongoCollection<Facility> facilities, string name, int size,
        NpgsqlDataSource operators)
    {
        directory = facilities.Database;
        fixture = sql;
        this.name = name;
        this.size = size;
    }

    public async Task InitializeAsync()
    {
        await Run("init");
#if FACILITIES
        // Only in the disposable scorer database. Profile the Rust client independently.
        await directory.RunCommandAsync<BsonDocument>(new BsonDocument("profile", 2));
#endif
        // Both runs install this source. Only the defective binding selects it.
        await new NpgsqlCommand("create view truncated_stops as select * from stops order by id limit 1",
            fixture).ExecuteNonQueryAsync();
    }

    public Task BackfillAsync() => Run("build", name, size.ToString());

    public async Task<Document?> GetAsync(string id) =>
        JsonSerializer.Deserialize<Document>(await Run("get", name, id));

#if CHANGES
    // Only translate the fixture type and JSON spelling. The compiled mapping
    // owns impact routing, including both sides of an owner change.
    static readonly JsonSerializerOptions Images = new(JsonSerializerDefaults.Web);

    public Task ApplyAsync<T>(T? before, T? after) where T : class
    {
        string input = typeof(T) == typeof(Load) ? "loads" :
            typeof(T) == typeof(Stop) ? "stops" :
            typeof(T) == typeof(Carrier) ? "carriers" :
            typeof(T) == typeof(Facility) ? "facilities" : throw new NotSupportedException(typeof(T).Name);
        // Omit absent images while preserving explicit nulls in complete rows.
        var images = new Dictionary<string, object> { ["input"] = input };
        if (before != null) images["before"] = before;
        if (after != null) images["after"] = after;
        var message = JsonSerializer.Serialize(images, Images);
        return Run("apply", name, size.ToString(), message);
    }
#endif

    async Task<string> Run(string operation, string? instance = null, string? arg = null, string? message = null)
    {
        string? resume = null;
#if RECOVERY
        if (operation == "build")
            resume = await Recovery.Pending(fixture, name);
#endif
        string session = "mv" + Guid.NewGuid().ToString("N");
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("MV_HOST")!)
        {
            RedirectStandardInput = message != null, RedirectStandardOutput = true,
            RedirectStandardError = true, UseShellExecute = false
        };
        start.Environment["COHESIVE_RESOURCE_ops"] =
            $"postgres://postgres:fixture-only@127.0.0.1:{fixture.Port}/{fixture.Database}?sslmode=disable&application_name={session}";
        start.Environment.Remove("COHESIVE_RESOURCE_directory");
#if FACILITIES
        if (operation is "build" or "apply")
            start.Environment["COHESIVE_RESOURCE_directory"] =
                $"mongodb://127.0.0.1:{MongoPort}/{fixture.Database}?appName={session}&directConnection=true&serverSelectionTimeoutMS=3000";
#endif
        start.ArgumentList.Add("mapping-backfill");
        start.ArgumentList.Add("view.cohesive");
        start.ArgumentList.Add(operation);
        if (instance != null) start.ArgumentList.Add(instance);
        if (arg != null) start.ArgumentList.Add(arg);
        using var process = Process.Start(start)!;
        var output = process.StandardOutput.ReadToEndAsync();
        var error = process.StandardError.ReadToEndAsync();
        if (message != null)
        {
            await process.StandardInput.WriteAsync(message);
            process.StandardInput.Close();
        }
        await process.WaitForExitAsync();
        if (process.ExitCode != 0)
        {
            var reason = (await error).Trim();
#if RECOVERY
            // Only the scorer's trigger raises P0166. All other process and
            // database errors must remain infrastructure failures.
            if ((operation is "build" or "apply") &&
                reason == "Error: \"PostgreSQL operation failed (P0166)\"")
            {
                await Recovery.Record(fixture, name, operation);
                throw new PostgresException("injected storage fault", "ERROR", "ERROR", "P0166");
            }
#endif
            if (operation == "build" && reason == "Error: \"source row limit exceeded\"")
            {
                // Inspect the failed candidate outside the runtime. The stock
                // check also inspects every surviving row and tries a cold read.
                using var progress = new NpgsqlCommand(
                    "select distinct last_root from observed where name=$1", fixture);
                progress.Parameters.AddWithValue(name);
                var cursor = (string?)await progress.ExecuteScalarAsync();
                File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new { overflowCursor = cursor }) + "\n");
                throw new InvalidOperationException(reason);
            }
            if ((operation is "get" or "apply") && reason == "Error: \"no published generation for this revision\"")
                throw new InvalidOperationException(reason);
            throw new IOException($"Runtime failed ({process.ExitCode}): {reason}");
        }
        if (operation is "build" or "apply")
        {
            // Keep one trace per process. Only the scorer resets its own counters.
            using var trace = new Probe();
#if FACILITIES
            await ServerTrace.Facilities(directory, session, trace);
#endif
            await ServerTrace.Observe(fixture, session, trace, operation == "apply", resume);
#if RECOVERY
            if (resume != null)
                await Recovery.Record(fixture, name, "published");
#endif
            Observer.ReverseLimits.AddRange(trace.ReverseLimits);
            Observer.Scans.AddRange(trace.Scans);
            Observer.Roots.AddRange(trace.Roots);
            Observer.Stops.AddRange(trace.Stops);
            Observer.Facilities.AddRange(trace.Facilities);
        }
        return await output;
    }
}

// SQLx bypasses Npgsql activity listeners. Use PostgreSQL statement logs
// for the disposable client session. No metrics come from the candidate.
static class ServerTrace
{
    // Use an independent client so profile reads never enter the candidate's probe.
    public static async Task Facilities(IMongoDatabase directory, string session, Probe probe)
    {
        using var monitor = new MongoClient($"mongodb://127.0.0.1:{Search.MongoPort}");
        var db = monitor.GetDatabase(directory.DatabaseNamespace.DatabaseName);
        var profile = db.GetCollection<BsonDocument>("system.profile");
        var events = await profile.Find(new BsonDocument("appName", session))
            .Sort(new BsonDocument("$natural", 1)).ToListAsync();
        foreach (var entry in events)
        {
            var cmd = entry["command"].AsBsonDocument;
            if (cmd.Contains("listCollections"))
                continue;
            if (entry["op"] != "query" || cmd.GetValue("find", "") != "facilities" ||
                cmd["limit"].ToInt64() != 101 || cmd["filter"].AsBsonDocument.ElementCount != 1 ||
                cmd["filter"]["_id"].AsBsonDocument.ElementCount != 1)
                throw new NotSupportedException($"Unrecognized MongoDB operation {cmd}");
            var keys = cmd["filter"]["_id"]["$in"].AsBsonArray;
            probe.Facilities.Add(keys.Select(key => key.AsString).ToArray());
        }
    }

    static async Task<List<(string Sql, string Detail)>> Statements(NpgsqlConnection db, string session)
    {
        // The collector can lag process exit. Wait for its disconnect record.
        for (int attempt = 0; attempt < 50; attempt++)
        {
            using var read = new NpgsqlCommand("select pg_read_file(pg_current_logfile('jsonlog'))", db);
            string log = (string)(await read.ExecuteScalarAsync())!;
            List<(string, string)> statements = [];
            foreach (var line in log.Split('\n').SkipLast(1))
            {
                if (!line.Contains(session, StringComparison.Ordinal))
                    continue;
                using var entry = JsonDocument.Parse(line);
                var record = entry.RootElement;
                if (!record.TryGetProperty("application_name", out var app) || app.GetString() != session)
                    continue;
                string message = record.GetProperty("message").GetString()!;
                if (message.StartsWith("disconnection:"))
                    return statements;
                if (message.StartsWith("execute ") || message.StartsWith("statement:"))
                {
                    string sql = message[(message.IndexOf(':') + 1)..].Trim().Replace("\"", "");
                    string detail = record.TryGetProperty("detail", out var value) ? value.GetString()! : "";
                    statements.Add((Regex.Replace(sql, @"\s+", " "), detail));
                }
            }
            await Task.Delay(20);
        }
        throw new NotSupportedException("Incomplete PostgreSQL session trace");
    }

    // Fixture keys are ASCII alphanumerics. Reject unknown encodings.
    static string Parameter(string detail, int slot)
    {
        var match = Regex.Match(detail, @"\$" + slot + @" = '([a-zA-Z0-9,{}]+)'");
        if (!match.Success)
            throw new NotSupportedException($"Unrecognized bind {slot}");
        return match.Groups[1].Value;
    }

    static string[] Keys(string detail, int slot)
    {
        string array = Parameter(detail, slot);
        if (!Regex.IsMatch(array, @"^\{[a-zA-Z0-9]+(,[a-zA-Z0-9]+)*\}$"))
            throw new NotSupportedException("Unrecognized key array");
        return array[1..^1].Split(',');
    }

    public static async Task Observe(NpgsqlConnection db, string session, Probe probe, bool change, string? resume)
    {
        int commits = 0, begins = 0;
        string[]? reverse = null;
        string? reverseInput = null;
        Dictionary<int, string[]> carriers = [];
        string? cursor = resume;
        bool scanning = false, written = false;
        foreach (var (sql, detail) in await Statements(db, session))
        {
            if (change)
            {
                if (sql == "BEGIN") begins++;
                if (sql == "COMMIT") commits++;
                if (sql.StartsWith("SELECT DISTINCT d.root FROM unnest("))
                {
                    if (begins != 1 || commits != 0 || !sql.EndsWith(
                        "WHERE scope=$1 AND input_id=$5 AND lookup=keys.lookup AND root>$2 ORDER BY root LIMIT $3 ) AS d ORDER BY d.root LIMIT $3")
                        || Parameter(detail, 5) is not ("facilities" or "carriers"))
                        throw new NotSupportedException(sql);
                    reverseInput ??= Parameter(detail, 5);
                    if (reverseInput != Parameter(detail, 5))
                        throw new Mismatch("reverse input changed across pages");
                    var requested = Keys(detail, 4);
                    if (reverse != null && !reverse.SequenceEqual(requested))
                        throw new Mismatch("reverse keys changed across pages");
                    reverse = requested;
                    string after = detail.Contains("$2 = ''") ? "" : Parameter(detail, 2);
                    if (after != (probe.Roots.LastOrDefault()?[^1] ?? "") ||
                        probe.ReverseLimits.Count != probe.Roots.Count)
                        throw new Mismatch("wrong reverse cursor");
                    probe.ReverseLimits.Add(int.Parse(Parameter(detail, 3)));
                    probe.ScanCursors.Add(after);
                    continue;
                }
                if (sql.Contains("public.cohesive_paged_documents") &&
                    (begins != 1 || commits != 0 || !scanning))
                    throw new Mismatch("document access outside refresh transaction");
            }
            if (sql.Contains("FROM public.loads "))
            {
                if (change)
                {
                    if (begins != 1 || commits != 0 || !sql.EndsWith(
                        "AS t WHERE t.id COLLATE C = ANY($1) ORDER BY t.id COLLATE C LIMIT $2"))
                        throw new NotSupportedException(sql);
                    var page = Keys(detail, 1);
                    if (int.Parse(Parameter(detail, 2)) != page.Length + 1)
                        throw new Mismatch("wrong point read bound");
                    probe.Roots.Add(page);
                    scanning = true;
                    written = false;
                    continue;
                }
                if (scanning)
                    throw new Mismatch("next root scan before page commit");
                var tail = cursor == null
                    ? "AS t ORDER BY t.id COLLATE C LIMIT $1"
                    : "AS t WHERE (t.id COLLATE C > $1) ORDER BY t.id COLLATE C LIMIT $2";
                if (!sql.EndsWith("FROM public.loads " + tail))
                    throw new NotSupportedException(sql);
                if (cursor != null && Parameter(detail, 1) != cursor)
                    throw new Mismatch("wrong keyset boundary");
                probe.Scans.Add(int.Parse(Parameter(detail, cursor == null ? 1 : 2)));
                scanning = true;
            }
            else if (Regex.IsMatch(sql, @"FROM public\.(truncated_)?stops "))
            {
                if (!sql.EndsWith("AS t WHERE t.load_id COLLATE C = ANY($1) LIMIT $2"))
                    throw new NotSupportedException(sql);
                if (!scanning || written || commits != 0 || Parameter(detail, 2) != "101")
                    throw new Mismatch("wrong child acquisition or overflow bound");
                probe.Stops.Add(Keys(detail, 1));
            }
            else if (sql.Contains("FROM public.carriers "))
            {
                if (!sql.EndsWith("AS t WHERE t.id COLLATE C = ANY($1) LIMIT $2"))
                    throw new NotSupportedException(sql);
                if (!scanning || written || commits != 0 || Parameter(detail, 2) != "101" ||
                    probe.Stops.Count == 0 || !carriers.TryAdd(probe.Stops.Count - 1, Keys(detail, 1)))
                    throw new Mismatch("unexpected carrier acquisition or overflow bound");
            }
            else if (sql.StartsWith("INSERT INTO public.cohesive_paged_documents"))
            {
                if (!scanning || written)
                    throw new Mismatch("unexpected document batch");
                var ids = Keys(detail, 2);
                if (!change) probe.Roots.Add(ids);
                cursor = ids[^1];
                written = true;
            }
            else if (sql == "COMMIT" && written)
            {
                scanning = written = false;
            }
            else if (Regex.IsMatch(sql, @"\b(from|join)\s+(public\.)?(loads|stops|truncated_stops|carriers)\b", RegexOptions.IgnoreCase))
                throw new NotSupportedException(sql);
        }
#if CARRIERS
        // Keep verification reads outside both the measured Rust session and
        // the scorer's instrumented candidate connection.
        await using var witness = new NpgsqlConnection(new NpgsqlConnectionStringBuilder(db.ConnectionString)
        {
            Password = "fixture-only"
        }.ConnectionString);
        await witness.OpenAsync();
        for (int i = 0; i < probe.Stops.Count; i++)
        {
            using var expected = new NpgsqlCommand("""
                select array(select distinct carrier_id collate "C" from loads
                             where id=any($1) and carrier_id is not null order by 1)
                """, witness);
            expected.Parameters.AddWithValue(probe.Stops[i]);
            if (!((string[])(await expected.ExecuteScalarAsync())!).SequenceEqual(carriers.GetValueOrDefault(i, [])))
                throw new Mismatch("carrier keys");
        }
        File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new
        {
            reverseInput, carrierBatches = carriers, roots = probe.Stops
        }) + "\n");
#endif
        if (change)
        {
            if (begins != 1 || commits != 1)
                throw new Mismatch("expected one transaction for all refresh pages");
            if (reverse != null)
            {
                if (probe.ReverseLimits.Count != probe.Roots.Count + 1)
                    throw new Mismatch("incomplete reverse scan");
                File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new
                {
                    reverse, limits = probe.ReverseLimits, cursors = probe.ScanCursors,
                    refresh = probe.Roots, owners = probe.Stops, facilities = probe.Facilities, commits
                }) + "\n");
                return;
            }
            if (probe.Roots.Count == 0)
                throw new Mismatch("expected a direct refresh or reverse scan");
            File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new
            {
                refresh = probe.Roots, owners = probe.Stops, facilities = probe.Facilities, commits
            }) + "\n");
            return;
        }
        if (resume != null)
            File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new
            {
                resume, acquired = probe.Roots
            }) + "\n");
        if (!scanning || written || probe.Scans.Count != probe.Roots.Count + 1)
            throw new NotSupportedException("Incomplete page instrumentation");
        File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new
        {
            limits = probe.Scans, batches = probe.Roots.Select(ids => ids.Length), stopReads = probe.Stops.Count,
            facilities = probe.Facilities
        }) + "\n");
    }
}

#if RECOVERY
// Observe storage independently of the SDK status command. A fresh host
// must bind its first seek to the actual committed cursor, without help
// from the scorer or the failed process.
static class Recovery
{
    public static async Task<string?> Pending(NpgsqlConnection db, string name)
    {
        using var cmd = new NpgsqlCommand("""
            select nullif(last_root,'') from cohesive_paged_generations
            where name=$1 and last_root is not null
            """, db);
        cmd.Parameters.AddWithValue(name);
        return await cmd.ExecuteScalarAsync() as string;
    }

    public static async Task Record(NpgsqlConnection db, string name, string outcome)
    {
        using var cmd = new NpgsqlCommand("""
            select g.id, g.last_root,
                array(select root from cohesive_paged_documents where scope=g.id order by root),
                array(select root||'/'||lookup from cohesive_paged_dependencies
                      where scope=g.id and input_id='facilities' order by root,lookup),
                array(select root||'/'||lookup from cohesive_paged_dependencies
                      where scope=g.id and input_id='carriers' order by root,lookup)
            from cohesive_paged_generations g where name=$1 order by g.last_root nulls first
            """, db);
        cmd.Parameters.AddWithValue(name);
        await using var rows = await cmd.ExecuteReaderAsync();
        List<object> generations = [];
        while (await rows.ReadAsync())
            generations.Add(new
            {
                id = rows.GetInt64(0), cursor = rows.IsDBNull(1) ? null : rows.GetString(1),
                roots = rows.GetFieldValue<string[]>(2), edges = rows.GetFieldValue<string[]>(3)
#if CARRIERS
                , carriers = rows.GetFieldValue<string[]>(4)
#endif
            });
        File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new { outcome, generations }) + "\n");
    }
}
#endif

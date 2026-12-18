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

    async Task<string> Run(string operation, params string[] arguments)
    {
        string session = "mv" + Guid.NewGuid().ToString("N");
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("MV_HOST")!)
        {
            RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false
        };
        start.Environment["COHESIVE_RESOURCE_ops"] =
            $"postgres://postgres:fixture-only@127.0.0.1:{fixture.Port}/{fixture.Database}?sslmode=disable&application_name={session}";
        start.Environment.Remove("COHESIVE_RESOURCE_directory");
#if FACILITIES
        if (operation == "build")
            start.Environment["COHESIVE_RESOURCE_directory"] =
                $"mongodb://127.0.0.1:{MongoPort}/{fixture.Database}?appName={session}&directConnection=true&serverSelectionTimeoutMS=3000";
#endif
        start.ArgumentList.Add("mapping-backfill");
        start.ArgumentList.Add("view.cohesive");
        start.ArgumentList.Add(operation);
        foreach (string argument in arguments)
            start.ArgumentList.Add(argument);
        using var process = Process.Start(start)!;
        var output = process.StandardOutput.ReadToEndAsync();
        var error = process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync();
        if (process.ExitCode != 0)
        {
            var reason = (await error).Trim();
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
            if (operation == "get" && reason == "Error: \"no published generation for this revision\"")
                throw new InvalidOperationException(reason);
            throw new IOException($"Runtime failed ({process.ExitCode}): {reason}");
        }
        if (operation == "build")
        {
#if FACILITIES
            await ServerTrace.Facilities(directory, session, Observer);
#endif
            await ServerTrace.Observe(fixture, session, Observer);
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

    public static async Task Observe(NpgsqlConnection db, string session, Probe probe)
    {
        string? cursor = null;
        bool scanning = false, written = false;
        foreach (var (sql, detail) in await Statements(db, session))
        {
            if (sql.Contains("FROM public.loads "))
            {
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
                if (!scanning || written || Parameter(detail, 2) != "101")
                    throw new Mismatch("wrong child acquisition or overflow bound");
                probe.Stops.Add(Keys(detail, 1));
            }
            else if (sql.StartsWith("INSERT INTO public.cohesive_paged_documents"))
            {
                if (!scanning || written)
                    throw new Mismatch("unexpected document batch");
                var ids = Keys(detail, 2);
                probe.Roots.Add(ids);
                cursor = ids[^1];
                written = true;
            }
            else if (sql == "COMMIT" && written)
            {
                scanning = written = false;
            }
            else if (Regex.IsMatch(sql, @"\b(from|join)\s+(public\.)?(loads|stops|truncated_stops)\b", RegexOptions.IgnoreCase))
                throw new NotSupportedException(sql);
        }
        if (!scanning || written || probe.Scans.Count != probe.Roots.Count + 1)
            throw new NotSupportedException("Incomplete page instrumentation");
        File.AppendAllText("pages.jsonl", JsonSerializer.Serialize(new
        {
            limits = probe.Scans, batches = probe.Roots.Select(ids => ids.Length), stopReads = probe.Stops.Count,
            facilities = probe.Facilities
        }) + "\n");
    }
}

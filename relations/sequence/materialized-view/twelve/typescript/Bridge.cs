using System.Diagnostics;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

// One worker per fixture process. The C# scorer continues to own all mutations,
// failure injection, expected results, the write trigger and page assertions.
sealed class Bridge : IDisposable
{
    readonly Process worker;
    readonly Probe? probe;
    public static Bridge Current { get; private set; } = null!;
    public Bridge(string[] args, Probe? probe)
    {
        this.probe = probe;
        var start = new ProcessStartInfo("node")
        {
            RedirectStandardInput = true, RedirectStandardOutput = true, UseShellExecute = false
        };
        start.ArgumentList.Add("../node/dist/worker.js");
        start.ArgumentList.Add(args[2].Split('_')[0]);
        foreach (var arg in args) start.ArgumentList.Add(arg);
        worker = Process.Start(start)!;
        Current = this;
    }

    public async Task<Document?> Call(object request)
    {
        await worker.StandardInput.WriteLineAsync(JsonSerializer.Serialize(request));
        var line = await worker.StandardOutput.ReadLineAsync() ?? throw new IOException("Node worker exited");
        using var json = JsonDocument.Parse(line);
        var result = json.RootElement;
        if (result.TryGetProperty("error", out var error))
        {
            if (result.GetProperty("code").ToString() == "P0166")
                throw new PostgresException("injected", "ERROR", "ERROR", "P0166");
            throw new InvalidOperationException(error.GetString());
        }
        if (probe != null)
        {
            foreach (var item in result.GetProperty("statements").EnumerateArray())
            {
                using var command = new NpgsqlCommand(item.GetProperty("text").GetString());
                foreach (var value in item.GetProperty("values").EnumerateArray())
                {
                    object parameter = value.ValueKind switch
                    {
                        JsonValueKind.Array => value.Deserialize<string[]>()!,
                        JsonValueKind.Number => value.GetInt32(),
                        _ => value.GetString()!
                    };
                    command.Parameters.AddWithValue(parameter);
                }
                probe.Observe(command.CommandText, command.Parameters);
            }
            foreach (var keys in result.GetProperty("lookups").EnumerateArray())
                probe.Facilities.Add(keys.Deserialize<string[]>() ?? throw new NotSupportedException("Unknown Mongo query"));
        }
        Metric.Last = result.GetProperty("metric").Deserialize<Metric>()!;
        return result.TryGetProperty("body", out var body) ? body.Deserialize<Document>() : null;
    }

    public void Dispose()
    {
        worker.StandardInput.Close();
        if (!worker.WaitForExit(5000))
        {
            worker.Kill();
            throw new IOException("Worker shutdown timed out");
        }
        int code = worker.ExitCode;
        worker.Dispose();
        if (code != 0) throw new IOException($"Worker failed ({code})");
    }
}

public sealed class Search : ISearch
{
    readonly string name;
    readonly int size;
    public Search(NpgsqlConnection sql, IMongoDatabase db, string name, int size, NpgsqlDataSource operators)
    {
        this.name = name;
        this.size = size;
    }

    public Task InitializeAsync() => Bridge.Current.Call(new { op = "init", name, size });
    public Task BackfillAsync() => Bridge.Current.Call(new { op = "backfill", name, size });
    public Task<Document?> GetAsync(string id) => Bridge.Current.Call(new { op = "get", name, size, id });
    public Task ApplyAsync<T>(T? before, T? after) where T : class =>
        Bridge.Current.Call(new { op = "apply", name, size, kind = typeof(T).Name, before, after });
}

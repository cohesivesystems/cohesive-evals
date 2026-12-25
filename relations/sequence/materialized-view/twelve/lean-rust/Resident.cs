using System.Diagnostics;
using System.Text.Json;
using MongoDB.Driver;
using Npgsql;

// Timing adapter only. The original .NET fixture still owns every source
// change, the operation clock, SQL statistics and the independent verifier.
sealed class Search : IAsyncDisposable
{
    readonly Process worker;
    static readonly JsonSerializerOptions Images = new(JsonSerializerDefaults.Web);

    public Search(NpgsqlConnection sql, IMongoDatabase directory, string name, int size, NpgsqlDataSource _)
    {
        var start = new ProcessStartInfo("./resident")
        {
            RedirectStandardInput = true, RedirectStandardOutput = true, UseShellExecute = false
        };
        start.ArgumentList.Add("view.cohesive");
        start.ArgumentList.Add(name);
        start.ArgumentList.Add(size.ToString());
        start.Environment["COHESIVE_RESOURCE_ops"] =
            $"postgres://postgres:fixture-only@127.0.0.1:{sql.Port}/{sql.Database}?sslmode=disable";
        var port = directory.Client.Settings.Server.Port;
        start.Environment["COHESIVE_RESOURCE_directory"] =
            $"mongodb://127.0.0.1:{port}/{directory.DatabaseNamespace.DatabaseName}?directConnection=true&serverSelectionTimeoutMS=3000";
        worker = Process.Start(start) ?? throw new IOException("Could not start resident host");
    }

    public Task InitializeAsync() => Expect("ready");

    public Task BackfillAsync() => Send("build");

    public Task ApplyAsync<T>(T before, T after) where T : class
    {
        string input = before switch
        {
            Stop => "stops",
            Facility => "facilities",
            _ => throw new NotSupportedException(typeof(T).Name)
        };
        return Send(JsonSerializer.Serialize(new { input, before, after }, Images));
    }

    async Task Send(string command)
    {
        await worker.StandardInput.WriteLineAsync(command);
        await Expect("ok");
    }

    async Task Expect(string expected)
    {
        if (await worker.StandardOutput.ReadLineAsync() != expected)
            throw new IOException($"Resident worker failed before {expected}");
    }

    public async ValueTask DisposeAsync()
    {
        using (worker)
        {
            worker.StandardInput.Close();
            await worker.WaitForExitAsync();
            if (worker.ExitCode != 0) throw new IOException("Resident worker exited unsuccessfully");
        }
    }
}

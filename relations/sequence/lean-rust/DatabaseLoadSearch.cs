using System.Diagnostics;
using System.Text.Json;

namespace LoadSearch.Application;

/// <summary>Forwards every call on the fixture service to one running Rust plan.</summary>
public sealed class DatabaseLoadSearch : IDisposable
{
    readonly Process worker;

    /// <summary>Bind paths once. The runtime owns all SQLite connections and queries.</summary>
    /// <param name="operationsPath">Existing operations database.</param>
    /// <param name="customersPath">Existing directory database.</param>
    public DatabaseLoadSearch(string operationsPath, string customersPath)
    {
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("LSM_RUNTIME")!)
        {
            UseShellExecute = false,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            ArgumentList = { "mapping-live", Environment.GetEnvironmentVariable("LSM_SEARCH")! }
        };
        start.Environment["COHESIVE_RESOURCE_operations"] = Path.GetFullPath(operationsPath);
        start.Environment["COHESIVE_RESOURCE_directory"] = Path.GetFullPath(customersPath);
        worker = Process.Start(start)!;
        // The original oracle owns one service but has no disposal hook.
        AppDomain.CurrentDomain.ProcessExit += OnExit;
    }

    /// <summary>Send just the invocation argument over the persistent pipe.</summary>
    /// <param name="region">The requested region, including an explicit null or empty string.</param>
    /// <returns>Rows or the relationship failure returned by Rust.</returns>
    public LoadSearchOutcome Search(string? region = null)
    {
        worker.StandardInput.WriteLine(JsonSerializer.Serialize(new { region }));
        worker.StandardInput.Flush();
        var line = worker.StandardOutput.ReadLine() ?? throw new EndOfStreamException("Mapping host exited.");
        return Bridge.Outcome(JsonSerializer.Deserialize<JsonElement>(line));
    }

    void OnExit(object? sender, EventArgs args) => Dispose();

    /// <summary>Signal EOF and reap the subprocess.</summary>
    public void Dispose()
    {
        AppDomain.CurrentDomain.ProcessExit -= OnExit;
        worker.StandardInput.Close();
        if (!worker.WaitForExit(3000))
            worker.Kill(entireProcessTree: true);
        worker.Dispose();
    }
}

using System.Diagnostics;
using System.Text.Json;

namespace LoadSearch.Application;

// Only the fixture transport lives here. Never resolve keys or sort rows in the bridge.
static partial class Bridge
{
    internal static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web);

    internal static LoadSearchOutcome Outcome(JsonElement reply)
    {
        if (reply.TryGetProperty("missing", out var missing))
            return LoadSearchOutcome.Failed(
                missing.GetProperty("relationship").GetString()!,
                missing.GetProperty("referenceId").GetString());
        return LoadSearchOutcome.Success(reply.GetProperty("rows").Deserialize<LoadSearchResult[]>(Options)!);
    }

    internal static JsonElement Map(string variable, object input)
    {
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("LSM_RUNTIME")!)
        {
            UseShellExecute = false,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            ArgumentList = { "mapping", Environment.GetEnvironmentVariable(variable)! }
        };
        using var process = Process.Start(start)!;
        process.StandardInput.WriteLine(JsonSerializer.Serialize(input, Options));
        process.StandardInput.Close();
        var response = process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        if (process.ExitCode != 0)
            throw new InvalidOperationException($"Mapping host exited with {process.ExitCode}.");
        return JsonSerializer.Deserialize<JsonElement>(response);
    }
}

/// <summary>Connects the original CLR checks to the selected Lean search revision.</summary>
public sealed class LoadSearchService : ILoadSearchService
{
    /// <summary>Runs the entire mapping in the Rust host.</summary>
    /// <param name="input">One complete snapshot.</param>
    /// <returns>The projected rows or the missing reference reported by Rust.</returns>
    public LoadSearchOutcome Execute(LoadSearchInput input)
    {
        var reply = Bridge.Map("LSM_SEARCH", input);
        return Bridge.Outcome(reply);
    }
}

/// <summary>Runs the independent customer-only mapping.</summary>
public sealed class CustomerLoadSummaryService : ICustomerLoadSummaryService
{
    /// <summary>Forwards the producer rows without filtering them.</summary>
    /// <param name="results">The complete search result.</param>
    /// <returns>The summaries produced by Rust.</returns>
    public IReadOnlyList<CustomerLoadSummary> Summarize(IReadOnlyList<LoadSearchResult> results) =>
        Bridge.Map("LSM_SUMMARY", new { results }).GetProperty("rows")
            .Deserialize<CustomerLoadSummary[]>(Bridge.Options)!;
}

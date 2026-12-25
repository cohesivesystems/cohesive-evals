using System.Diagnostics;
using System.Text.Json;

namespace LoadSearch.Application;

/// <summary>Original edit request passed unchanged to the Rust host.</summary>
public sealed record LoadEdit(string Id, string DispatchLane, string? DispatchNote);

/// <summary>Transport for the fixture's edit operation. The host owns the database connection.</summary>
/// <param name="operationsPath">Existing operations file seeded by the scorer.</param>
public sealed class DatabaseLoadEditor(string operationsPath)
{
    /// <summary>Submit one complete request and wait for the writer to exit.</summary>
    /// <param name="edit">Public DTO, including any explicit null.</param>
    /// <param name="cancellation">Cancellation before dispatch.</param>
    /// <returns>The matched-row result returned by the host.</returns>
    public async Task<bool> EditAsync(LoadEdit edit, CancellationToken cancellation = default)
    {
        cancellation.ThrowIfCancellationRequested();
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("LSM_RUNTIME")!)
        {
            UseShellExecute = false,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            ArgumentList = { "mapping-update", Environment.GetEnvironmentVariable("LSM_EDIT")! }
        };
        start.Environment["COHESIVE_RESOURCE_operations"] = Path.GetFullPath(operationsPath);
        using var worker = Process.Start(start)!;
        await worker.StandardInput.WriteLineAsync(JsonSerializer.Serialize(edit, Bridge.Options));
        worker.StandardInput.Close();
        var response = await worker.StandardOutput.ReadToEndAsync();
        await worker.WaitForExitAsync();
        if (worker.ExitCode != 0)
            throw new InvalidOperationException($"Edit host exited with {worker.ExitCode}.");
        return JsonSerializer.Deserialize<bool>(response);
    }
}

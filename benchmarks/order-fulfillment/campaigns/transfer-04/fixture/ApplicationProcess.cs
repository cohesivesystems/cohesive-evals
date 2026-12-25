using System.Collections.Concurrent;
using System.Diagnostics;
using Fulfillment.Application;

internal sealed class ApplicationProcess : IAsyncDisposable
{
    readonly Process process;
    readonly ConcurrentQueue<string> logs = new();
    readonly TaskCompletionSource<string> listening = new(TaskCreationOptions.RunContinuationsAsynchronously);
    public HttpClient Http { get; private set; } = null!;

    static ProcessStartInfo Launch(string connection, params string[] arguments)
    {
        var start = new ProcessStartInfo("dotnet")
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        start.Environment["ConnectionStrings__Orders"] = connection;
        start.Environment["Logging__LogLevel__Default"] = "Warning";
        start.Environment["Logging__LogLevel__Microsoft.Hosting.Lifetime"] = "Information";
        start.ArgumentList.Add(typeof(Order).Assembly.Location);
        foreach (var argument in arguments)
            start.ArgumentList.Add(argument);
        return start;
    }

    ApplicationProcess(string connection)
    {
        process = new Process
        {
            StartInfo = Launch(connection, "--urls", "http://127.0.0.1:0"),
            EnableRaisingEvents = true
        };
        process.OutputDataReceived += (_, ev) =>
        {
            if (ev.Data is not { } line) return;
            logs.Enqueue(line);
            const string prefix = "Now listening on: ";
            var start = line.IndexOf(prefix, StringComparison.Ordinal);
            if (start >= 0)
                listening.TrySetResult(line[(start + prefix.Length)..]);
        };
        process.ErrorDataReceived += (_, ev) =>
        {
            if (ev.Data is { } line) logs.Enqueue(line);
        };
        process.Exited += (_, _) => listening.TrySetException(new InvalidOperationException("Application exited during startup."));
        process.Start();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
    }

    public static async Task<ApplicationProcess> Start(string connection)
    {
        var app = new ApplicationProcess(connection);
        try
        {
            var address = await app.listening.Task.WaitAsync(TimeSpan.FromSeconds(30));
            app.Http = new HttpClient { BaseAddress = new Uri(address), Timeout = TimeSpan.FromSeconds(15) };
            return app;
        }
        catch (Exception error)
        {
            await app.DisposeAsync();
            throw new InvalidOperationException($"Startup failed.{Environment.NewLine}{string.Join(Environment.NewLine, app.logs)}", error);
        }
    }

    public static async Task Migrate(string connection)
    {
        using var process = Process.Start(Launch(connection, "--migrate"))!;
        var output = process.StandardOutput.ReadToEndAsync();
        var errors = process.StandardError.ReadToEndAsync();
        try
        {
            await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(30));
            Checks.That(process.ExitCode == 0, $"Migration failed: {await output}{await errors}");
        }
        finally
        {
            if (!process.HasExited) process.Kill();
        }
    }

    public async ValueTask DisposeAsync()
    {
        Http?.Dispose();
        if (!process.HasExited) process.Kill();
        await process.WaitForExitAsync();
        process.Dispose();
    }
}

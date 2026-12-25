using System.Diagnostics;
using System.Net;
using System.Net.Sockets;

// The child inherits the disposable database and scheduler connections.
internal sealed class TestHost(Process process, HttpClient http) : IAsyncDisposable
{
    public HttpClient Http { get; } = http;

    public static async Task<TestHost> Start(string application)
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var address = new Uri($"http://127.0.0.1:{((IPEndPoint)listener.LocalEndpoint).Port}");
        listener.Stop();
        var start = new ProcessStartInfo("dotnet") { UseShellExecute = false };
        start.ArgumentList.Add(application);
        start.Environment["ASPNETCORE_URLS"] = address.ToString();
        start.Environment.Remove("FULFILLMENT_SETUP");
        var child = Process.Start(start) ?? throw new InvalidOperationException("Application did not start");
        var host = new TestHost(child, new HttpClient { BaseAddress = address });
        try
        {
            using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(30));
            while (!child.HasExited)
            {
                try
                {
                    using var response = await host.Http.GetAsync("/", deadline.Token);
                    return host; // Any HTTP response establishes readiness.
                }
                catch (HttpRequestException)
                {
                    await Task.Delay(150, deadline.Token);
                }
            }
            throw new InvalidOperationException($"Application exited with {child.ExitCode}");
        }
        catch
        {
            await host.DisposeAsync();
            throw;
        }
    }

    public async ValueTask DisposeAsync()
    {
        Http.Dispose();
        if (!process.HasExited)
            process.Kill(entireProcessTree: true);
        await process.WaitForExitAsync();
        process.Dispose();
    }
}

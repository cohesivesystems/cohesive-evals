using System.Diagnostics;

// Abrupt restart on the same external scheduler. Each invocation uses a fresh intent.
static class Recovery
{
    public static async Task Run()
    {
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(90));
        var id = Guid.NewGuid().ToString("N");
        string receipt;
        using (var first = Start(id))
        {
            try
            {
                string? line;
                do
                {
                    line = await first.StandardOutput.ReadLineAsync(deadline.Token);
                    if (line is null) throw new Exception("Host exited before admission");
                } while (!line.StartsWith("RECEIPT ", StringComparison.Ordinal));
                receipt = line["RECEIPT ".Length..];
            }
            finally
            {
                await Kill(first);
            }
        }
        using var second = Start(id, receipt);
        try
        {
            var trace = await second.StandardOutput.ReadToEndAsync(deadline.Token);
            await second.WaitForExitAsync(deadline.Token);
            if (second.ExitCode != 0) throw new Exception($"Restart failed: {trace[^Math.Min(trace.Length, 1200)..]}");
            Console.WriteLine("PASS reader denied POST, writer admitted, host killed, writer denied GET, reader recovered, receipt replayed");
        }
        finally
        {
            await Kill(second);
        }
    }

    static Process Start(params string[] arguments)
    {
        var start = new ProcessStartInfo("dotnet") { RedirectStandardOutput = true, UseShellExecute = false };
        start.ArgumentList.Add(typeof(Recovery).Assembly.Location);
        foreach (var argument in arguments) start.ArgumentList.Add(argument);
        return Process.Start(start) ?? throw new Exception("Host startup failed");
    }

    static async Task Kill(Process child)
    {
        if (!child.HasExited) child.Kill(entireProcessTree: true);
        await child.WaitForExitAsync();
    }
}

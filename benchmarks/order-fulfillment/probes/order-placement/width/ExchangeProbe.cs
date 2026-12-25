using System.Buffers.Binary;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Text;

// Only for the sequential diagnostic on the disposable database. Timed waves connect directly.
sealed class ExchangeProbe : IAsyncDisposable
{
    readonly TcpListener listener = new(IPAddress.Loopback, 0);
    readonly CancellationTokenSource stop = new();
    readonly Task relay;
    readonly object gate = new();
    readonly List<Turn> turns = [];
    bool recording, replying;

    sealed class Turn
    {
        internal readonly long Sent = Stopwatch.GetTimestamp();
        internal long LastReply;
        internal readonly MemoryStream Bytes = new();

        // Read PostgreSQL backend message lengths, never TCP packet counts. Keep only command
        // tags and synchronization counts. A reset or BEGIN can ride with the first lock.
        internal object Describe()
        {
            var data = Bytes.ToArray().AsSpan();
            var tags = new List<string>();
            int ready = 0;
            while (!data.IsEmpty)
            {
                if (data.Length < 5) throw new InvalidDataException("Truncated backend header");
                int length = BinaryPrimitives.ReadInt32BigEndian(data[1..]);
                if (length < 4 || length >= data.Length) throw new InvalidDataException("Incomplete response");
                if (data[0] == 'C') tags.Add(Encoding.ASCII.GetString(data.Slice(5, length - 5)));
                if (data[0] == 'Z') ++ready;
                data = data[(length + 1)..];
            }
            if (ready == 0 || tags.Count == 0) throw new InvalidDataException("Incomplete database exchange");
            return new { tags, ready, ticks = LastReply - Sent };
        }
    }

    internal ExchangeProbe(string host, int port)
    {
        listener.Start();
        relay = Relay(host, port);
    }

    internal int Port => ((IPEndPoint)listener.LocalEndpoint).Port;

    internal void Start()
    {
        lock (gate)
        {
            turns.Clear();
            replying = recording = true;
        }
    }

    internal object[] Finish()
    {
        lock (gate)
        {
            recording = false;
            return turns.Select(turn => turn.Describe()).ToArray();
        }
    }

    async Task Relay(string host, int port)
    {
        using var client = await listener.AcceptTcpClientAsync(stop.Token);
        using var server = new TcpClient();
        await server.ConnectAsync(host, port, stop.Token);
        server.NoDelay = client.NoDelay = true;
        var a = client.GetStream();
        var b = server.GetStream();
        var requests = Pump(a, b, false);
        var responses = Pump(b, a, true);
        var finished = await Task.WhenAny(requests, responses);
        stop.Cancel();
        await finished;
        await Task.WhenAll(requests, responses);
    }

    async Task Pump(NetworkStream from, NetworkStream to, bool response)
    {
        var bytes = new byte[16384];
        while (true)
        {
            int n = await from.ReadAsync(bytes, stop.Token);
            if (n == 0) return;
            lock (gate)
            {
                if (recording)
                {
                    if (!response && replying) turns.Add(new Turn());
                    if (response)
                    {
                        turns[^1].LastReply = Stopwatch.GetTimestamp();
                        turns[^1].Bytes.Write(bytes, 0, n);
                    }
                    replying = response;
                }
            }
            await to.WriteAsync(bytes.AsMemory(0, n), stop.Token);
        }
    }

    public async ValueTask DisposeAsync()
    {
        stop.Cancel();
        listener.Stop();
        try { await relay; }
        catch (OperationCanceledException) when (stop.IsCancellationRequested) { }
        finally { stop.Dispose(); }
    }
}

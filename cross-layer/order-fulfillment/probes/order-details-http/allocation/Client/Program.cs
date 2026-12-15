using System.Diagnostics;
using System.Net.Http.Json;
using System.Text.Json;

// One persistent client per host. Each worker waits for its complete response
// before sending the next request. No retries or independent arrival clock.
var config = JsonSerializer.Deserialize<Config>(File.ReadAllText(args[0]))!;
var clients = config.Urls.ToDictionary(entry => entry.Key, entry => new HttpClient(
    new SocketsHttpHandler { UseProxy = false, MaxConnectionsPerServer = config.Pool })
    { BaseAddress = new Uri(entry.Value), Timeout = TimeSpan.FromSeconds(20) });
var observations = new List<object>();
var warmups = new Dictionary<string, int>();
var sessionCalls = new Dictionary<string, int>();
var before = new Dictionary<string, Backend[]>();
var after = new Dictionary<string, Backend[]>();
foreach (var (label, client) in clients)
{
    // Open the whole pool before exercising it through the real endpoint.
    await Pool(client);
    for (int attempt = 1; attempt <= 5; attempt++)
    {
        await Read(client, config.Pool, config.Warm);
        var backends = await Pool(client);
        if (backends.Length == config.Pool &&
            backends.All(b => b.Plans.TryGetValue(config.Sql[label], out var counts) && counts[0] > 0))
        {
            // After auto-prepare, exercise each final treatment once at full
            // concurrency. Release all connections for the initial snapshot.
            if (config.Sessions.Length != 0)
            {
                await Sessions(client, label, "start", 0);
                await Read(client, config.Pool, config.Warm);
                await Sessions(client, label, "end", config.Warm);
                backends = await Pool(client);
            }
            warmups.Add(label, attempt * config.Warm);
            before.Add(label, backends);
            break;
        }
    }
    if (!before.ContainsKey(label)) throw new InvalidDataException($"Incomplete prepared pool for {label}.");
}
foreach (var label in config.Sessions)
    await Sessions(clients[label], label, "start", 0);
foreach (var (label, concurrency) in config.Schedule)
{
    var client = clients[label];
    var start = await Counters(client);
    var (elapsed, ticks) = await Read(client, concurrency, config.Count);
    var end = await Counters(client);
    observations.Add(new { label, concurrency, start, end, elapsed, ticks });
}
foreach (var (label, client) in clients)
{
    if (config.Sessions.Contains(label))
    {
        int count = config.Schedule.Count(batch => batch.Label == label) * config.Count;
        sessionCalls.Add(label, await Sessions(client, label, "end", count));
    }
    after.Add(label, await Pool(client));
    client.Dispose();
}
File.WriteAllText(args[1], JsonSerializer.Serialize(new
{
    frequency = Stopwatch.Frequency, warmups, before, after, observations, sessionCalls
}, JsonSerializerOptions.Web));

async Task<(long, long[])> Read(HttpClient client, int concurrency, int count)
{
    if (count % concurrency != 0) throw new InvalidDataException("Uneven batch.");
    var times = new long[count];
    var gate = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
    var workers = Enumerable.Range(0, concurrency).Select(Loop).ToArray();
    long start = Stopwatch.GetTimestamp();
    gate.SetResult();
    await Task.WhenAll(workers);
    return (Stopwatch.GetTimestamp() - start, times);

    async Task Loop(int worker)
    {
        await gate.Task;
        for (int i = worker; i < count; i += concurrency)
        {
            var begin = Stopwatch.GetTimestamp();
            using var response = await client.GetAsync("/orders/small/details");
            var bytes = await response.Content.ReadAsByteArrayAsync();
            times[i] = Stopwatch.GetTimestamp() - begin;
            if ((int)response.StatusCode != 200 || !bytes.AsSpan().SequenceEqual(config.Body))
                throw new InvalidDataException("Wrong Order Details response.");
        }
    }
}

async Task<int> Sessions(HttpClient client, string label, string action, int expected)
{
    if (!config.Sessions.Contains(label)) return 0;
    using var response = await client.PostAsync($"/__probe/session/{action}", null);
    response.EnsureSuccessStatusCode();
    var actual = await response.Content.ReadFromJsonAsync<int>();
    return actual == expected ? actual : throw new InvalidDataException("Session read count mismatch.");
}

static async Task<Backend[]> Pool(HttpClient client) =>
    await client.GetFromJsonAsync<Backend[]>("/__probe/pool") ?? throw new InvalidDataException();
static async Task<Snapshot> Counters(HttpClient client) =>
    await client.GetFromJsonAsync<Snapshot>("/__probe/counters") ?? throw new InvalidDataException();

record Backend(int Pid, Dictionary<string, long[]> Plans);
record Snapshot(int Pid, long Ticks, long Allocated, int[] Collections);
record Batch(string Label, int Concurrency);
record Config(Dictionary<string, string> Urls, Dictionary<string, string> Sql, int Pool,
    int Warm, int Count, byte[] Body, Batch[] Schedule, string[] Sessions);

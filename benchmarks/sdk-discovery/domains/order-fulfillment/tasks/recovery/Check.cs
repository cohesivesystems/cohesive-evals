using System.Net.Http.Json;

var supplier = new Supplier();
using var client = new HttpClient(supplier) { BaseAddress = new("https://warehouse.invalid/") };
HoldRequest hold = new("sku7", 3);
Check("existing", await Solution.Hold(client, "old", hold) == "ticket19" && supplier.Posts == 0);
Check("refusal", await Solution.Hold(client, "bad", hold) == "shortage" && supplier.Posts == 0);
Check("fresh-refusal", await Solution.Hold(client, "low", hold) == "empty" && supplier.Posts == 1);
Check("fresh", await Solution.Hold(client, "new", hold) == "ticket20" && supplier.Posts == 2);
bool lost = false;
try { await Solution.Hold(client, "lost", hold); }
catch (HttpRequestException) { lost = true; }
Check("lost", lost && supplier.Posts == 3);
Check("resume", await Solution.Hold(client, "lost", hold) == "ticket21" && supplier.Posts == 3);
Check("lookup-first", supplier.Calls.SequenceEqual(["old","bad","low","+low","new","+new","lost","+lost","lost"]));

sealed class Supplier : HttpMessageHandler
{
    public int Posts;
    public List<string> Calls = [];
    bool committed;

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage message, CancellationToken token)
    {
        var path = message.RequestUri!.AbsolutePath;
        if (message.Method == HttpMethod.Get && path.StartsWith("/holds/by-key/"))
        {
            var key = path.Split('/').Last();
            Calls.Add(key);
            return key switch
            {
                "old" => new() { Content = JsonContent.Create(new Receipt("ticket19")) },
                "bad" => new((System.Net.HttpStatusCode)422) { Content = JsonContent.Create(new Refusal("shortage")) },
                "lost" when committed => new() { Content = JsonContent.Create(new Receipt("ticket21")) },
                _ => new(System.Net.HttpStatusCode.NotFound)
            };
        }
        if (message.Method != HttpMethod.Post || path != "/holds" ||
            await message.Content!.ReadFromJsonAsync<HoldRequest>(token) != new HoldRequest("sku7",3))
            throw new InvalidDataException();
        Posts++;
        var id = message.Headers.GetValues("Idempotency-Key").Single();
        Calls.Add("+" + id);
        if (id == "lost")
        {
            committed = true;
            throw new HttpRequestException("reply lost");
        }
        if (id == "low") return new((System.Net.HttpStatusCode)422) { Content = JsonContent.Create(new Refusal("empty")) };
        return new() { Content = JsonContent.Create(new Receipt("ticket20")) };
    }
}

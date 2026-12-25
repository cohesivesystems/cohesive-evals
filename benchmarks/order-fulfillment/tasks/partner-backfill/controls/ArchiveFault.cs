using System.Net.Http.Json;
using System.Text.Json.Nodes;

namespace Fulfillment.Application;

// Compiled only into deliberately broken variants. Both references receive
// the same fault after HTTP acquisition and before page deserialization.
internal enum ArchiveFault { PromoteStale, RepeatEnd }

internal sealed class BrokenArchive(ArchiveFault fault) : DelegatingHandler
{
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
    {
        var response = await base.SendAsync(request, ct);
        if (request.RequestUri?.AbsolutePath != "/history/orders") return response;
        var page = await response.Content.ReadFromJsonAsync<JsonObject>(ct);
        var orders = page!["orders"]!.AsArray();
        if (fault == ArchiveFault.RepeatEnd && orders.Count == 0)
        {
            using var extra = new HttpRequestMessage(HttpMethod.Get, request.RequestUri);
            using var repeated = await base.SendAsync(extra, ct);
            repeated.EnsureSuccessStatusCode();
        }
        if (fault == ArchiveFault.PromoteStale)
        {
            foreach (var row in orders)
                if (row!["revision"]!.GetValue<int>() == 2) row["revision"] = 4;
        }
        // Reading the stream consumed it. Both controls must leave a readable page.
        response.Content.Dispose();
        response.Content = JsonContent.Create(page);
        return response;
    }
}

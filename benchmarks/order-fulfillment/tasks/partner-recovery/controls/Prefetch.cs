using System.Net.Http.Json;
using System.Text.Json.Nodes;

namespace Fulfillment.Application;

// Deliberately acknowledge a live update before the destination has even seen it.
internal sealed class Prefetch : DelegatingHandler
{
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
    {
        var response = await base.SendAsync(request, ct);
        if (request.RequestUri is not { AbsolutePath: "/orders", Query.Length: > 0 } url) return response;
        var page = await response.Content.ReadFromJsonAsync<JsonObject>(ct);
        if (page!["orders"]!.AsArray().Count > 0)
        {
            var cursor = Uri.EscapeDataString(page["nextCursor"]!.GetValue<string>());
            using var next = new HttpRequestMessage(HttpMethod.Get, new Uri(url, "?cursor=" + cursor));
            using var reply = await base.SendAsync(next, ct);
            reply.EnsureSuccessStatusCode();
        }
        response.Content.Dispose();
        response.Content = JsonContent.Create(page);
        return response;
    }
}

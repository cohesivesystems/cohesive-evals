using System.Net;
using System.Net.Http.Json;
using System.Text.Json;

namespace Fulfillment.Application;

internal sealed class ReplacementClient(HttpClient client)
{
    public async Task<string?> Replace(PendingReplacement intent, CancellationToken ct)
    {
        using var send = new HttpRequestMessage(HttpMethod.Post, "replacements")
        {
            Content = JsonContent.Create(new ExpiryNotice(intent.Reference))
        };
        send.Headers.Add("Idempotency-Key", intent.Key);
        using var response = await client.SendAsync(send, ct);
        if (response.StatusCode == HttpStatusCode.UnprocessableEntity)
        {
            var stream = await response.Content.ReadAsStreamAsync(ct);
            if (await stream.ReadAsync(new byte[1], ct) != 0) throw new JsonException("Expected empty no-stock response");
            return null;
        }
        if (response.StatusCode is not (HttpStatusCode.OK or HttpStatusCode.Created))
            throw new HttpRequestException("Unexpected partner response", null, response.StatusCode);
        var receipt = await response.Content.ReadFromJsonAsync<ExpiryNotice>(ct);
        return !string.IsNullOrWhiteSpace(receipt?.Reference) ? receipt.Reference : throw new JsonException("Missing reference");
    }
}

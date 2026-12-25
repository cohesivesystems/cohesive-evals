namespace Fulfillment.Application;

internal sealed class PartnerSource
{
    readonly HttpClient http;

    internal PartnerSource(string partner, HttpClient http) => this.http = http;

    public Task<OrderPage> ReadAsync(string? after, CancellationToken ct) =>
        PartnerFeed.GetAsync(http, after, ct);
}

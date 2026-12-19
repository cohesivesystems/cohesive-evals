using Cohesive.Contracts;
using Cohesive.Integrations;
using Cohesive.Integrations.Authoring;

namespace Fulfillment.Application;

// Only infrastructure selects the source. Payload hints cannot supply a partner.
internal sealed record PageSelection(string Partner, string? After);

internal sealed class PartnerSource : IntegrationModel<PageSelection>
{
    const string Format = "orders/v1";
    readonly IngestionHandle<PageSelection> pages;
    readonly IntegrationProvider<PageSelection> provider;
    readonly ConnectionReference connection = ConnectionReference.Named("orders");
    readonly ConnectionBindings bindings;
    readonly IntegrationRuntime runtime;
    readonly IngestionLedgerAddress address;

    sealed record PageCommit(string Receipt);
    sealed record Settled(bool Done);
    sealed record AllRecords(bool RequireAcceptance);
    sealed record SourceRules(bool StableRevisions);

    public PartnerSource(string partner, HttpClient http) : base("partner/orders", "1")
    {
        address = new("orders", partner, "fulfillment", "local");
        var profile = ProviderOperationProfile.Define("orders/feed", "1", partner, "GET /orders", "HTTP");
        var source = IntegrationConnection.Define("orders/site", "1", partner, partner, "HTTP",
            http.BaseAddress!.AbsoluteUri);
        bindings = new ConnectionBindings().Bind(connection, source);
        runtime = new IntegrationRuntime().Register(profile, source, http);

        var recovery = Recovery("retry").StableRequestIdentity().ReconcileAmbiguousOutcomes()
            .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1));
        var acquire = Request<PageSelection>("read").Result<OrderPage>("page").Recovery(recovery);
        var publish = Request<OrderPage>("publish").Result<PageCommit>("accepted").Recovery(recovery);
        var settle = Request<PageCommit>("settle").Result<Settled>("complete").Recovery(recovery);
        var coverage = Property("coverage").Kind(ContractPropertyKinds.DataIntegrity).Invariant()
            .Predicate(new AllRecords(true)).Assume(new SourceRules(true))
            .Subject(p => p.Partner).KeyDomain("partner/order").Boundary(publish).Cursor(p => p.After, Format);
        pages = Ingestion("pages").Acquire(acquire).Publish(publish).Settle(settle).Requires(coverage);
        provider = pages.Provider(profile);
    }

    public Task<OrderPage> ReadAsync(string? after, CancellationToken ct)
    {
        var page = pages.For(new(address.Source, after)).Use(provider).Through(connection)
            .ForConsumer(address).Compile(bindings);
        if (!page.IsSuccessful)
            throw new InvalidOperationException(string.Join("; ", page.Validation.Diagnostics.Select(d => d.Message)));
        return PartnerFeed.GetAsync(runtime.Resolve<HttpClient>(page), after, ct);
    }
}

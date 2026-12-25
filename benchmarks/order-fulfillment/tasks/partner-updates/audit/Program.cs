// Reproduce the gap using public package APIs only. No provider or database is contacted.
using Cohesive.Contracts;
using Cohesive.Execution;
using Cohesive.Integrations;
using Cohesive.Integrations.Authoring;
using Cohesive.Model.Serialization;

var address = new IngestionLedgerAddress("orders", "partner-a", "warehouse", "local");

IntegrationCompilation Compile(bool requireCoverage)
{
    var pages = new Pull(requireCoverage).Pages;
    var feed = pages.Provider("partner", "GET /orders", "HTTP");
    return pages.For(new Page("b&9")).Use(feed).WithAccount("partner-a").ForConsumer(address).Compile();
}

var unbound = Compile(false);
if (unbound.IsSuccessful || !unbound.Validation.Diagnostics.Any(d => d.Code == "integrations.binding.reference"))
    throw new InvalidOperationException("Expected a missing property diagnostic.");

var scoped = Compile(true);
if (scoped.IsSuccessful || !scoped.Validation.Diagnostics.Any(d => d.Message.Contains("interval")))
    throw new InvalidOperationException("Expected a date interval requirement.");
Console.WriteLine(scoped.Validation.Diagnostics.First().Message);

// The flow itself is valid independently of provider binding.
var spec = unbound.Documents.Single(d => d.Kind == IngestionDefinitionDocuments.Kind);
var protocols = unbound.Documents.Where(d => d.Kind == InteractionContractDocuments.Kind);
if (!InteractionContractCatalog.TryCreate(protocols, out var contracts).IsValid)
    throw new InvalidOperationException("Expected valid request contracts.");
var lowered = IngestionDefinitionDocuments.TryLower(spec, contracts, out var process);
if (!lowered.IsValid || process is null ||
    !lowered.Diagnostics.Any(d => d.Code == "integrations.ingestion.realization.unqualified"))
    throw new InvalidOperationException("Expected an unqualified physical realization.");

var ledger = new InMemoryIngestionLedger();
var origin = new ExecutionProvenance(new("audit", "1"), new("audit/consumer"), DocumentOrigin.Generated);
ExecutionDefinitionDocument Advance(string id, int version, string cursor) =>
    IngestionLedgerDocuments.Create(new IngestionLedgerAdvance(address, spec.Reference, version,
        new IngestionCursorPosition("partner", cursor), new(id, "payload/" + id, "commit/" + id)), origin);

var first = Advance("one", 0, "b&9");
var attempts = new[] { first, Advance("two", 1, "R?5"), first, Advance("three", 1, "a+2") };
var results = new List<IngestionLedgerDisposition>();
foreach (var request in attempts)
    results.Add((await ledger.AdvanceAsync(request, default)).Disposition);
Console.WriteLine(string.Join(", ", results));
if (!results.SequenceEqual([IngestionLedgerDisposition.Advanced, IngestionLedgerDisposition.Advanced,
        IngestionLedgerDisposition.Replayed, IngestionLedgerDisposition.Conflict]) ||
    (await ledger.ReadAsync(address, default))?.Position != new IngestionCursorPosition("partner", "R?5"))
    throw new InvalidOperationException("Replaying the old publication must preserve the latest cursor.");

sealed record Page(string Cursor);
sealed record Prepared(string Reference);
sealed record Receipt(string Reference);
sealed record Settled(string Id);
sealed record Rejected(string Reason);
sealed record Coverage(bool EveryRecord);
sealed record Assumptions(bool StableRevisions);

sealed class Pull : IntegrationModel<Page>
{
    public IngestionHandle<Page> Pages { get; }

    public Pull(bool requireCoverage) : base("probe/feed", "v1")
    {
        var recovery = Recovery("safe").StableRequestIdentity().ReconcileAmbiguousOutcomes()
            .ReusePriorDisposition().RetainEvidenceFor(TimeSpan.FromDays(1));
        var acquire = Request<Page>("read").Result<Prepared>("prepared").Failure<Rejected>("failed").Recovery(recovery);
        var publish = Request<Prepared>("publish").Result<Receipt>("committed").Failure<Rejected>("failed").Recovery(recovery);
        var settle = Request<Receipt>("settle").Result<Settled>("done").Failure<Rejected>("failed").Recovery(recovery);
        Pages = Ingestion("pages").Acquire(acquire).Publish(publish).Settle(settle);
        if (requireCoverage)
            Pages.Requires(Property("accounted").Kind(ContractPropertyKinds.DataIntegrity).Invariant()
                .Predicate(new Coverage(true)).Assume(new Assumptions(true))
                .Scope(scope => scope.Subject(p => p.Cursor).KeyDomain("partner/page")
                    .Boundary(publish).TimeBasis("source cursor")));
    }
}

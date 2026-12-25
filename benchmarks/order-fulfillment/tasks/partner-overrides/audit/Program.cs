// Pin the upgrade boundary using the public SDK. No database or remote provider.
using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Cohesive.Execution;
using Cohesive.Integrations;
using Cohesive.Integrations.Authoring;
using Cohesive.Model;
using Cohesive.Model.Authoring;
using Cohesive.Model.Serialization;
using Cohesive.Processes.IR;
using Cohesive.Storage;

var address = new IngestionLedgerAddress("orders", "site", "fulfillment", "local");
var ledger = new InMemoryIngestionLedger();
var source = new Source();
using var client = new HttpClient(source) { BaseAddress = new("https://example.invalid") };

HttpCursorIngestion<Page, int> Feed(string revision) =>
    new(address, client, "/orders", "orders/v1", p => p.Rows, p => p.Next, new Destination(revision), ledger);

if (await Feed("2").PollAsync() != 1 || await Feed("2").PollAsync() != 0)
    throw new InvalidOperationException("Expected initial publication and idle resume.");
var before = await ledger.ReadAsync(address, default);
if (source.Reads != 2 || before?.Position != new IngestionCursorPosition("orders/v1", "saved"))
    throw new InvalidOperationException("Missing original checkpoint.");

var upgraded = Feed("3");
var definition = upgraded.Compile("saved").Binding!.GetDefinition<IngestionProviderBinding>().Contract.Ingestion;
var proposal = IngestionLedgerDocuments.Create(new(address, definition, before.Revision,
    new IngestionCursorPosition("orders/v1", "next"), new("next-page", "content", "receipt")),
    new(new("audit", "1"), new("audit/feed"), DocumentOrigin.Generated));
var verdict = IngestionLedgerReduction.Evaluate(before, null, proposal);
if (verdict.Disposition != IngestionLedgerDisposition.Conflict ||
    verdict.DiagnosticCode != "integrations.ledger.definition-migration-required")
    throw new InvalidOperationException("Expected definition migration to be required.");
try
{
    await upgraded.PollAsync();
    throw new InvalidDataException("Recheck whether explicit migration is still required.");
}
catch (InvalidOperationException error) when (error.Message == "Incompatible or expired feed checkpoint.")
{
    if (source.Reads != 2 || before != await ledger.ReadAsync(address, default))
        throw new InvalidOperationException("The failed upgrade must not poll or change progress.");
    Console.WriteLine("Same command resumed. Changed command refused before HTTP. Original cursor intact.");
}

// A visible delta identifies the edited field, regardless of label. It cannot prove a skipped proposal.
var opening = JsonSerializer.SerializeToElement(new[] { "2027-02-01", "Front desk" });
var manual = JsonSerializer.SerializeToElement(new[] { "2027-02-02", "Front desk" });
var amended = JsonSerializer.SerializeToElement(new[] { "2027-02-02", "Side entrance" });
EntityTimeline Render(string label)
{
    var policy = new EntityAuditPolicy([new("ShipDate", "shipDate", label), new("Note", "note", "Note")], " → ", ", ");
    return policy.Project("order", [opening, manual, amended, amended])!;
}

var original = Render("Requested date");
var renamed = Render("Dispatch date");
if (original.Changes.Count != 2 || renamed.Changes.Count != 2 ||
    original.Changes[0].Summary == renamed.Changes[0].Summary ||
    original.Changes[0].Fields.Keys.Single() != "shipDate" || renamed.Changes[0].Fields.Keys.Single() != "shipDate" ||
    renamed.Changes[1].Fields.Keys.Single() != "note")
    throw new InvalidDataException("Review audit history before inferring field decisions.");
Console.WriteLine("Renamed label, stable field keys. Only the note changed. No delta for the skipped date or replay.");

sealed record Page(int[] Rows, string Next);

sealed class Source : HttpMessageHandler
{
    public int Reads { get; private set; }

    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
    {
        var expected = Reads == 0 ? "" : "?cursor=saved";
        if (request.RequestUri?.Query != expected) throw new InvalidOperationException("Unexpected cursor.");
        var page = new Page(++Reads == 1 ? [1] : [], "saved");
        return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = JsonContent.Create(page) });
    }
}

// Only the document revision changes. This stub acknowledges publication without any business logic.
sealed class Destination(string revision) : IProcessPublication<int>
{
    static readonly ValueContract Number = new(new ScalarTypeRef(ScalarTypeKind.Int32));
    public ExecutionDefinitionDocument Document { get; } = ProcessDefinitionDocuments.Create(new("accept"), new(revision),
        new(Number, Number, new("return"), [new ReturnProcessNode(new("return"), Expr.BoundValue(ProcessBindingIds.Input))],
            ProcessRecoveryPolicy.ContinueAttempt), new(new("audit", "1"), new("audit/feed"), DocumentOrigin.Generated));
    public InteractionAuthorityScope Scope { get; } = new("fulfillment", "local");
    public ProcessPublicationTarget Target => new(Document.Reference, ["Accepted"], ["Conflict"]);
    public ValueTask<PublicationDecision> PublishAsync(string source, int record, CancellationToken cancellationToken) =>
        ValueTask.FromResult(PublicationDecision.Accepted);
}

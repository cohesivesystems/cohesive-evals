using Cohesive.Integrations;

namespace Fulfillment.Application;

internal static class FeedProgress
{
    internal static async Task<IResult> Read(IServiceProvider services, DispatchManifest manifest,
        string partner, long now, CancellationToken ct)
    {
        var address = new IngestionLedgerAddress("orders", partner, "fulfillment", "local");
        var ledger = services.GetRequiredService<IIngestionLedger>();
        var issues = services.GetRequiredService<IIngestionIssueStore>();
        var entry = await ledger.ReadAsync(address, ct);
        if (entry is not null && entry.Position is not IngestionCursorPosition)
            return Results.StatusCode(503);
        var cursor = (entry?.Position as IngestionCursorPosition)?.Token;
        return await manifest.Report(partner, now, cursor, async change =>
        {
            var issue = await issues.FindAsync(new(address, change.ExternalId, change.Revision), ct);
            return issue is { Resolved: false } ? issue.Reason : null;
        });
    }
}

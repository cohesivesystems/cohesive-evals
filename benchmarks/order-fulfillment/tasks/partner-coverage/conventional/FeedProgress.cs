using Npgsql;

namespace Fulfillment.Application;

internal static class FeedProgress
{
    internal static async Task<IResult> Read(IServiceProvider services, DispatchManifest manifest,
        string partner, long now, CancellationToken ct)
    {
        var db = services.GetRequiredService<NpgsqlDataSource>();
        var issues = services.GetRequiredService<CartonIssues>();
        await using var read = db.CreateCommand("""
            SELECT cursor_token FROM partner_progress WHERE partner=$1 AND stream='live'
            """);
        read.Parameters.AddWithValue(partner);
        var cursor = await read.ExecuteScalarAsync(ct) as string;
        return await manifest.Report(partner, now, cursor, async change =>
        {
            var issue = await issues.FindAsync(partner, change.ExternalId, change.Revision, ct);
            return issue is { Resolved: false } ? issue.Reason : null;
        });
    }
}

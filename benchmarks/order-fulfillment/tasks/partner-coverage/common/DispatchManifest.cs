using System.Text.Json;

namespace Fulfillment.Application;

internal sealed record Dispatch(string ExternalId, int Revision, long PublishedAt);
internal sealed record Page(string After, Dispatch[] Changes);

internal sealed class DispatchManifest(Page[] pages)
{
    readonly Dispatch[] changes = pages.SelectMany(p => p.Changes)
        .DistinctBy(c => (c.ExternalId, c.Revision)).ToArray();

    public static void Map(WebApplication app)
    {
        if (app.Configuration["Coverage:Manifest"] is not { } json) return;
        var feeds = JsonSerializer.Deserialize<Dictionary<string, Page[]>>(json, JsonSerializerOptions.Web)!
            .ToDictionary(p => p.Key, p => new DispatchManifest(p.Value), StringComparer.Ordinal);
        app.MapGet("/partners/{partner}/coverage", async (string partner, HttpContext http, CancellationToken ct) =>
        {
            if (!http.User.HasClaim("origin", "console")) return Results.StatusCode(403);
            if (!feeds.TryGetValue(partner, out var manifest)) return Results.NotFound();
            var now = app.Services.GetRequiredService<TimeProvider>().GetUtcNow().ToUnixTimeSeconds();
            return await FeedProgress.Read(http.RequestServices, manifest, partner, now, ct);
        });
    }

    public async Task<IResult> Report(string partner, long now, string? cursor,
        Func<Dispatch, Task<string?>> openIssue)
    {
        var page = cursor is null ? -1 : Array.FindIndex(pages, p => p.After == cursor);
        if (cursor is not null && page < 0) return Results.StatusCode(503);
        var processed = pages.Take(page + 1).SelectMany(p => p.Changes)
            .DistinctBy(c => (c.ExternalId, c.Revision)).Count();
        var unresolved = new List<object>();
        var through = changes.Length;
        long lag = 0;
        for (var i = 0; i < changes.Length; i++)
        {
            var change = changes[i];
            var age = now - change.PublishedAt;
            if (i < processed)
            {
                if (await openIssue(change) is not { } reason) continue;
                unresolved.Add(new { change.ExternalId, change.Revision, reason, ageSeconds = age });
            }
            through = Math.Min(through, i);
            lag = Math.Max(lag, age);
        }
        return Results.Ok(new { partner, announced = changes.Length, processed,
            covered = processed - unresolved.Count, through, lagSeconds = lag, unresolved });
    }
}

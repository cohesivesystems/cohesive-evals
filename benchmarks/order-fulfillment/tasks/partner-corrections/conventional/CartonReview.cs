using System.Security.Claims;

namespace Fulfillment.Application;

internal static class CartonReview
{
    internal const string Route = "partners/{partner}/issues/{externalId}/{revision:int}";

    internal static async Task<IResult> Read(string partner, string externalId, int revision,
        ClaimsPrincipal user, CartonIssues issues, CancellationToken ct)
    {
        if (!user.HasClaim("origin", "console")) return Results.StatusCode(403);
        var issue = await issues.FindAsync(partner, externalId, revision, ct);
        return issue is null ? Results.NotFound()
            : Results.Ok(new { partner, externalId, revision, issue.Reason, issue.Resolved });
    }
}

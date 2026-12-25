using System.Security.Claims;

namespace Fulfillment.Application;

// Evaluator-provided authentication for the disconnected fixture only.
// The request supplies an opaque credential. Actor and source come from the trusted registry.
internal static class ActivityFixture
{
    public static void UseActivityIdentity(this WebApplication app)
    {
        var identities = new Dictionary<string, (string Actor, string Source)>(StringComparer.Ordinal)
        {
            [Token("A")] = ("operator-a", "console"),
            [Token("B")] = ("operator-b", "console"),
            [Token("Bot")] = ("auto-ship", "integration")
        };
        app.UseRouting();
        app.Use(async (http, next) =>
        {
            var pattern = (http.GetEndpoint() as RouteEndpoint)?.RoutePattern.RawText?.TrimStart('/');
            if (pattern is null || !(pattern.EndsWith("/activity", StringComparison.Ordinal)
                || (HttpMethods.IsPost(http.Request.Method) && pattern.StartsWith("orders/{id}/", StringComparison.Ordinal))))
            {
                await next(http);
                return;
            }
            if (!identities.TryGetValue(http.Request.Headers.Authorization.ToString(), out var identity))
            {
                http.Response.StatusCode = StatusCodes.Status401Unauthorized;
                return;
            }
            http.User = new ClaimsPrincipal(new ClaimsIdentity([
                new Claim(ClaimTypes.NameIdentifier, identity.Actor),
                new Claim("origin", identity.Source)
            ], "fixture"));
            await next(http);
        });
    }

    static string Token(string key) => "Bearer " + (Environment.GetEnvironmentVariable("ACTIVITY_" + key)
        ?? throw new InvalidOperationException("Missing test credential."));
}

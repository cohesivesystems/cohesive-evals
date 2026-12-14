using System.Security.Claims;
using Cohesive.Adapters.AspNet;
using Cohesive.Identity;
using Cohesive.Prelude;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Authorization.Policy;

// This test-only host authenticates opaque fixture tokens. The application owns all grant decisions.
await FulfillmentApp.Run(args, services =>
{
    services.AddSingleton<IStartupFilter, TrustedCallers>();
    services.AddSingleton<IHttpOperationContextEnricher, CallerContext>();
    services.AddSingleton<IAuthorizationMiddlewareResultHandler, DenialStatus>();
});

sealed class TrustedCallers : IStartupFilter
{
    public Action<IApplicationBuilder> Configure(Action<IApplicationBuilder> next) => app =>
    {
        var tokens = new Dictionary<string, (string Actor, string[] Grants)>();
        void Register(string actor, params string[] grants)
        {
            var token = Environment.GetEnvironmentVariable("FIXTURE_" + actor);
            if (string.IsNullOrEmpty(token)) throw new InvalidOperationException("Missing test caller");
            tokens.Add("Bearer " + token, (actor, grants));
        }
        Register("reader", "fulfillment.read");
        Register("writer", "fulfillment.write");
        Register("neither");
        Register("both", "fulfillment.read", "fulfillment.write");
        app.Use(async (http, run) =>
        {
            if (!tokens.TryGetValue(http.Request.Headers.Authorization.ToString(), out var caller))
            {
                http.Response.StatusCode = 401;
                return;
            }
            var identity = new ClaimsIdentity("fixture");
            identity.AddClaim(new Claim(ClaimTypes.Name, caller.Actor));
            foreach (var grant in caller.Grants) identity.AddClaim(new Claim("permission", grant));
            http.User = new ClaimsPrincipal(identity);
            await run();
        });
        next(app);
    };
}

sealed class CallerContext : IHttpOperationContextEnricher
{
    public ValueTask<OperationContext> EnrichAsync(HttpContext http, OperationContext context)
    {
        var actor = new PrincipalRef(http.User.Identity!.Name!, PrincipalKind.User);
        var scope = new ScopeRef("local", "demo", PartitionKey: "local");
        var permissions = http.User.FindAll("permission").Select(c => c.Value);
        var caller = new IdentityContext(actor,
            EffectiveScope: new([scope], ScopeSelectionMode.Single, ScopeSelectionSource.Ambient),
            Grants: [new(actor, scope, [.. permissions], "test")]);
        return ValueTask.FromResult(context.WithIdentityContext(caller));
    }
}

// Translate the middleware decision without requiring a cookie redirect or a production sign-in scheme.
sealed class DenialStatus : IAuthorizationMiddlewareResultHandler
{
    public Task HandleAsync(RequestDelegate next, HttpContext http, AuthorizationPolicy policy, PolicyAuthorizationResult result)
    {
        if (result.Succeeded) return next(http);
        http.Response.StatusCode = result.Forbidden ? 403 : 401;
        return Task.CompletedTask;
    }
}

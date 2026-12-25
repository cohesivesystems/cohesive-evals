using System.Security.Claims;
using Cohesive.Adapters.AspNet;
using Cohesive.Prelude;
using Cohesive.Storage;

namespace Fulfillment.Application;

sealed class Activity : IHttpOperationContextEnricher
{
    public ValueTask<OperationContext> EnrichAsync(HttpContext http, OperationContext context)
    {
        if (HttpMethods.IsPost(http.Request.Method) && http.User.Identity?.IsAuthenticated == true)
        {
            var route = (RouteEndpoint)http.GetEndpoint()!;
            context = context.WithAuditAttribution(new(
                http.User.FindFirstValue(ClaimTypes.NameIdentifier)!,
                http.User.FindFirstValue("origin")!,
                route.RoutePattern.RawText!.Split('/')[^1],
                Guid.NewGuid()));
        }
        return ValueTask.FromResult(context);
    }

    public static void Map(WebApplication app, IEntityAuditReader orders, IEntityAuditReader stock)
    {
        app.MapGet("/orders/{id}/activity", (string id, CancellationToken ct) => Read(orders, id, ct));
        app.MapGet("/inventory/{sku}/activity", (string sku, CancellationToken ct) => Read(stock, sku, ct));
    }

    static async Task<IResult> Read(IEntityAuditReader reader, string id, CancellationToken ct)
    {
        var entries = await reader.ReadActivityAsync(FulfillmentStoragePolicy.LocalPartition, id, cancellationToken: ct);
        return entries is null ? Results.NotFound() : Results.Ok(entries);
    }
}

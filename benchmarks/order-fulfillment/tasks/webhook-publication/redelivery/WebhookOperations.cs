namespace Fulfillment.Application;

public sealed record Attempt(Guid Id, string Kind, string Outcome);

public static class WebhookOperations
{
    public static void MapWebhookOperations(this WebApplication app,
        Func<string, string, CancellationToken, Task<Attempt[]>> read,
        Func<string, string, CancellationToken, Task<bool?>> resend)
    {
        var token = app.Configuration["WEBHOOK_OPERATOR"];
        if (string.IsNullOrWhiteSpace(token)) return;
        var group = app.MapGroup("/operations/webhooks/{customer}");
        group.AddEndpointFilter(async (context, next) =>
        {
            if (context.HttpContext.Request.Headers.Authorization.ToString() != $"Bearer {token}")
                return Results.Unauthorized();
            return await next(context);
        });
        group.MapGet("", async (string customer, string eventId, CancellationToken ct) =>
        {
            var history = await read(customer, eventId, ct);
            return history.Length == 0 ? Results.NotFound() : Results.Ok(history);
        });
        group.MapPost("/redeliver", async (string customer, string eventId, CancellationToken ct) =>
            await resend(customer, eventId, ct) switch
            {
                true => Results.NoContent(),
                false => Results.StatusCode(502),
                null => Results.NotFound()
            });
    }
}

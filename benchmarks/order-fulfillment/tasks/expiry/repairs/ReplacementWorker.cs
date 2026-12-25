using System.Text.Json;
using Npgsql;

namespace Fulfillment.Application;

internal sealed record ExpiryNotice(string Reference);

internal sealed class ReplacementWorker(PartnerReservationStore store, ReplacementClient partner,
    ILogger<ReplacementWorker> log) : BackgroundService
{
    public static void Map(WebApplication app)
    {
        app.MapPost("/orders/{id}/partner-expiries", async (string id, ExpiryNotice notice, PartnerReservationStore store) =>
            string.IsNullOrWhiteSpace(notice.Reference) ? Results.BadRequest() : Results.StatusCode(await store.Expire(id, notice.Reference)));
        app.MapGet("/partner-recovery-reviews", (PartnerReservationStore store, CancellationToken ct) =>
            store.ReadRecoveryReviews(ct));
    }

    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try
            {
                var pending = await store.ReadReplacing(ct);
                await Parallel.ForEachAsync(pending, new ParallelOptions { MaxDegreeOfParallelism = 8, CancellationToken = ct },
                    async (item, token) =>
                    {
                        try
                        {
                            var reference = await partner.Replace(item, token);
                            await store.CompleteReplacement(item, reference, token);
                        }
                        catch (Exception ex) when (!token.IsCancellationRequested &&
                            ex is HttpRequestException or JsonException or OperationCanceledException)
                        {
                            log.LogDebug(ex, "Replacement {Key} awaits reconciliation", item.Key);
                        }
                    });
            }
            catch (NpgsqlException ex)
            {
                log.LogWarning(ex, "Pending replacements could not be reconciled");
            }
            await Task.Delay(TimeSpan.FromMilliseconds(150), ct);
        }
    }
}

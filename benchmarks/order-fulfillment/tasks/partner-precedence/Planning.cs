using System.Globalization;
using System.Text.Json;

namespace Fulfillment.Application;

internal sealed record PlanningUpdate(
    string Partner, string ExternalId, int Revision, string? RequestedShipDate = null,
    string? DeliveryNote = null, bool WithdrawDate = false, bool WithdrawNote = false)
{
    public bool Valid =>
        !string.IsNullOrWhiteSpace(Partner) && !string.IsNullOrWhiteSpace(ExternalId) && Revision > 0
        && (RequestedShipDate != null || DeliveryNote != null || WithdrawDate || WithdrawNote)
        && (RequestedShipDate == null || (!WithdrawDate && DateOnly.TryParseExact(RequestedShipDate,
            "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out _)))
        && (DeliveryNote == null || (!WithdrawNote && !string.IsNullOrWhiteSpace(DeliveryNote)
            && !DeliveryNote.Contains('\0')));

    // Compare the typed patch, including omission vs withdrawal, independently of JSON member order.
    public string Patch() => JsonSerializer.Serialize(new { RequestedShipDate, DeliveryNote, WithdrawDate, WithdrawNote });
}

internal static class DeliveryPolicy
{
    // I7.1 keeps the promise in RequestedShipDate while protected and restores the partner date on release.
    public static Delivery Resolve(string requested, string partnerNote, string owner, string planDate, string planNote) =>
        new(owner != "" || planDate == "" ? requested : planDate,
            partnerNote != "" ? partnerNote : planNote, owner);
}

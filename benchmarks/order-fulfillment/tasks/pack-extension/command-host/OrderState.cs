using System.Text.Json.Serialization;
using Cohesive.Transitions.Authoring;

namespace Fulfillment.Application;

/// <summary>Stock for one SKU in the local demo partition.</summary>
/// <param name="Sku">Inventory observation identity.</param>
/// <param name="Partition">Explicit local-demo partition.</param>
/// <param name="Available">Current available quantity, guarded by the reservation transition.</param>
[DomainEntity(typeof(FulfillmentDomain), "example/inventory")]
public sealed record InventoryItem(
    [property: JsonPropertyName(FulfillmentDomain.InventoryIdField)] string Sku,
    [property: JsonPropertyName("partition")] string Partition,
    [property: JsonPropertyName("available")] int Available,
    [property: JsonPropertyName("maxPerOrder")] int MaxPerOrder = int.MaxValue);

/// <summary>One reservation linking an order to a stock item; multiple reservations per order are permitted.</summary>
/// <param name="Id">Reservation observation identity.</param>
/// <param name="Partition">Explicit local-demo partition.</param>
/// <param name="OrderId">Referenced order observation identity.</param>
/// <param name="Sku">Referenced inventory observation identity.</param>
/// <param name="Quantity">Positive reserved quantity.</param>
[DomainEntity(typeof(FulfillmentDomain), "example/reservation")]
public sealed record Reservation(
    [property: JsonPropertyName("id")] string Id,
    [property: JsonPropertyName("partition")] string Partition,
    [property: JsonPropertyName("orderId")] string OrderId,
    [property: JsonPropertyName(FulfillmentDomain.InventoryIdField)] string Sku,
    [property: JsonPropertyName("quantity")] int Quantity);

/// <summary>POCO authoring source for the canonical order state.</summary>
/// <param name="Id">Order identity, serialized under its stable canonical field name.</param>
/// <param name="Status">Current lifecycle state.</param>
/// <param name="Partition">Storage partition, not an authorization boundary.</param>
[DomainEntity(typeof(FulfillmentDomain), "example/order")]
public sealed record Order(
    [property: JsonPropertyName(FulfillmentDomain.OrderIdField)] string Id,
    [property: JsonPropertyName(FulfillmentDomain.PartitionField)] string Partition,
    [property: JsonPropertyName("status")] OrderStatus Status = OrderStatus.Draft,
    [property: JsonPropertyName("shippingHold")] bool ShippingHold = false,
    [property: JsonPropertyName("remaining")] int Remaining = 1);

/// <summary>Closed lifecycle contract; serialized names are durable domain values.</summary>
[JsonConverter(typeof(JsonStringEnumConverter<OrderStatus>))]
public enum OrderStatus
{
    /// <summary>Order may be submitted.</summary>
    [JsonStringEnumMemberName("Draft")] Draft,
    /// <summary>Order has been submitted.</summary>
    [JsonStringEnumMemberName("Submitted")] Submitted,
    /// <summary>Terminal cancelled order.</summary>
    [JsonStringEnumMemberName("Cancelled")] Cancelled,
    [JsonStringEnumMemberName("Packed")] Packed,
    [JsonStringEnumMemberName("Shipped")] Shipped
}

/// <summary>Quantity-only inventory intent; the binding selects the authoritative SKU.</summary>
/// <param name="Quantity">Positive units to reserve or release.</param>
public sealed record StockQuantity(int Quantity);

/// <summary>Joined order view with zero or more reservations.</summary>
/// <param name="Id">Order identity.</param>
/// <param name="Status">Current lifecycle state.</param>
/// <param name="Reservations">Joined reservations ordered by identity.</param>
public sealed record OrderDetails(string Id, OrderStatus Status, IReadOnlyList<ReservationSummary> Reservations);

/// <summary>One reservation and its current inventory availability, not an event-sourced snapshot.</summary>
/// <param name="Id">Reservation identity.</param>
/// <param name="Sku">Inventory identity.</param>
/// <param name="Quantity">Reserved quantity.</param>
/// <param name="AvailableStock">Current availability in the query snapshot.</param>
public sealed record ReservationSummary(string Id, string Sku, int Quantity, int AvailableStock);

public sealed record ErrorResponse(string Code);

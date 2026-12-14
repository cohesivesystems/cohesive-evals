public sealed record HoldRequest(string Sku, int Units);
public sealed record Receipt(string Id);
public sealed record Refusal(string Code);

using Cohesive.Adapters.Postgres.Integrations;
using Cohesive.Integrations;
using Npgsql;

namespace Fulfillment.Application;

internal sealed class CartonIssues(NpgsqlDataSource database)
{
    readonly PostgresIngestionIssueStore store = new(database);

    internal static IngestionLedgerAddress Address(string partner) => new("orders", partner, "fulfillment", "local");

    internal Task MigrateAsync() => PostgresIngestionIssueStore.MigrateAsync(database);

    internal IngestionRecordIsolation<PartnerOrders.Incoming> Isolation =>
        new(store, row => new(row.ExternalId, row.Revision, row.Issue));

    internal ValueTask<IngestionIssue?> FindAsync(string partner, string externalId, int revision, CancellationToken ct) =>
        store.FindAsync(new(Address(partner), externalId, revision), ct);
}

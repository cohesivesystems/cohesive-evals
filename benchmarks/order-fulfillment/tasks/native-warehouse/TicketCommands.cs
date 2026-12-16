using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Processes.Authoring;
using Cohesive.Transitions.Authoring;
using Npgsql;

namespace Fulfillment.Application;

public sealed record TicketInput(StagedPosition Position, string OrderId,
    string Location, int Priority, string Sku, int Quantity) : IStagedRow;

internal sealed partial class TicketCommands
{
    internal sealed record Assignment(string Id, string Tenant, string Location, int Priority);
    internal sealed record Line(string Id, string Tenant, string OrderId, string Sku, int Quantity);

    readonly DomainEntity<Assignment> Assignments;
    readonly DomainEntity<Line> Lines;
    readonly Transition<StagedImportCursor, StagedPosition, bool> Advance = StagedImportCursor.Advance;
    readonly Transition<Assignment, TicketInput, bool> Assign;
    readonly Transition<Line, TicketInput, bool> AddLine;

    public TicketCommands()
    {
        var domain = new DomainModelBuilder();
        Assignments = domain.Entity<Assignment>("warehouse/assignment");
        Lines = domain.Entity<Line>("warehouse/line");
        Assign = Assignments.Transition<TicketInput, bool>(new("warehouse/assign"), new("1"), t => t
            .CreatesFrom(new("ticket"), row => new Assignment(row.OrderId, "local", row.Location, row.Priority))
            .Return(true));
        AddLine = Lines.Transition<TicketInput, bool>(new("warehouse/add-line"), new("1"), t => t
            .CreatesFrom(new("line"), row => new Line(row.OrderId, "local", row.OrderId, row.Sku, row.Quantity))
            .Return(true));
    }

    void Declare()
    {
        Process.Atomic<TicketInput, bool>("ImportTicket", async (process, row) =>
        {
            var accepted = await process.TryTransition(Advance, row.Position.BatchId, row.Position);
            if (!accepted) return false;
            await process.Transition(Assign, row.OrderId, row);
            await process.Transition(AddLine, row.OrderId, row);
            return true;
        }, id: "warehouse/import-ticket");
    }

    public PostgresStagedImport<TicketInput> Bind(NpgsqlDataSource db)
    {
        var storage = PostgresPersistenceBindings.Define(new("warehouse"), b =>
        {
            StagedImportCursor.Map(b, "picking_import_jobs");
            b.Entity(Assignments, PostgresEntityRepositoryMapping.For(Assignments).Table("public", "picking_assignment")
                .Identity(x => x.Id, "order_id").Partition(x => x.Tenant, "tenant")
                .Column(x => x.Location, "location").Column(x => x.Priority, "priority").Build());
            b.Entity(Lines, PostgresEntityRepositoryMapping.For(Lines).Table("public", "picking_line")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant").Column(x => x.OrderId, "order_id")
                .Column(x => x.Sku, "sku").Column(x => x.Quantity, "quantity").Build());
        }).Bind(db, authority: "warehouse");
        // The worker reads only the local warehouse's immutable feed.
        return new(storage, ImportTicket, new("warehouse", "local"),
            (_, _) => ValueTask.FromResult(true), TimeSpan.FromSeconds(5), new("public", "picking_history"),
            static (position, row) => new(position, (string)row["order_id"], (string)row["location"],
                (int)row["priority"], (string)row["sku"], (int)row["quantity"]), maximumRate: 128);
    }
}

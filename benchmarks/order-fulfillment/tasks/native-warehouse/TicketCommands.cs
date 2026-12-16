using Cohesive.Prelude;
using Cohesive.Adapters.Postgres;
using Cohesive.Adapters.Postgres.Services;
using Cohesive.Execution;
using Cohesive.Model;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.Execution;
using Cohesive.Storage;
using Cohesive.Transitions.Authoring;
using Npgsql;

namespace Fulfillment.Application;

public sealed record TicketInput(string Batch, int Expected, int Ordinal, string OrderId,
    string Location, int Priority, string Sku, int Quantity);

internal sealed partial class TicketCommands
{
    internal sealed record Cursor(string Id, string Tenant, string State, int Imported, int Total, int Last);
    internal sealed record Assignment(string Id, string Tenant, string Location, int Priority);
    internal sealed record Line(string Id, string Tenant, string OrderId, string Sku, int Quantity);

    readonly DomainEntity<Cursor> Jobs;
    readonly DomainEntity<Assignment> Assignments;
    readonly DomainEntity<Line> Lines;
    readonly Transition<Cursor, TicketInput, bool> Advance;
    readonly Transition<Assignment, TicketInput, bool> Assign;
    readonly Transition<Line, TicketInput, bool> AddLine;

    public TicketCommands()
    {
        var domain = new DomainModelBuilder();
        Jobs = domain.Entity<Cursor>("warehouse/import");
        Assignments = domain.Entity<Assignment>("warehouse/assignment");
        Lines = domain.Entity<Line>("warehouse/line");
        Advance = Jobs.Transition<TicketInput, bool>(new("warehouse/advance"), new("1"), t => t
            .Requires((job, row) => job.State == "Running" && job.Imported == row.Expected, (_, _) => false)
            .Set(job => job.State, (job, row) => row.Expected + 1 == job.Total ? "Completed" : "Running")
            .Set(job => job.Imported, (_, row) => row.Expected + 1)
            .Set(job => job.Last, (_, row) => row.Ordinal).Return(true));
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
            var accepted = await process.TryTransition(Advance, row.Batch, row);
            if (!accepted) return false;
            await process.Transition(Assign, row.OrderId, row);
            await process.Transition(AddLine, row.OrderId, row);
            return true;
        }, id: "warehouse/import-ticket");
    }

    public Func<TicketInput, CancellationToken, Task<bool>> Bind(NpgsqlDataSource db)
    {
        var storage = PostgresPersistenceBindings.Define(new("warehouse"), b =>
        {
            b.Entity(Jobs, PostgresEntityRepositoryMapping.For(Jobs).Table("public", "picking_import_jobs")
                .Identity(x => x.Id, "batch_id").Partition(x => x.Tenant, "tenant")
                .Column(x => x.State, "state").Column(x => x.Imported, "imported")
                .Column(x => x.Total, "total").Column(x => x.Last, "last_ordinal").Build());
            b.Entity(Assignments, PostgresEntityRepositoryMapping.For(Assignments).Table("public", "picking_assignment")
                .Identity(x => x.Id, "order_id").Partition(x => x.Tenant, "tenant")
                .Column(x => x.Location, "location").Column(x => x.Priority, "priority").Build());
            b.Entity(Lines, PostgresEntityRepositoryMapping.For(Lines).Table("public", "picking_line")
                .Identity(x => x.Id, "id").Partition(x => x.Tenant, "tenant").Column(x => x.OrderId, "order_id")
                .Column(x => x.Sku, "sku").Column(x => x.Quantity, "quantity").Build());
        }).Bind(db, authority: "warehouse");
        // The worker reads only the local warehouse's immutable feed.
        var command = storage.PrepareAtomic(ImportTicket, new("warehouse", "local"),
            (_, _) => ValueTask.FromResult(true), TimeSpan.FromSeconds(5));
        return async (ticket, ct) => (await command.ExecuteAsync(
            OperationContext.Create(cancellationToken: ct), ticket)).RequireResult();
    }
}

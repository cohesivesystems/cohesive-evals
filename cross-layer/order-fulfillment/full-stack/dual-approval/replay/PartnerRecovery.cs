using System.Text.Json.Serialization;
using Cohesive.Api.Execution.Services;
using Cohesive.Processes.Authoring;
using Cohesive.Processes.IR;
using Cohesive.Transitions.Authoring;
using Cohesive.Transitions.Model;

namespace Fulfillment.Application;

public sealed record RecoveryCommand(string OrderId, string Reference, string IncidentId,
    string Site, string Actor, string Key) : IActorCommand;

internal sealed record RecoveryEvidence(string ProposedBy, string? ApprovedBy);

[DomainEntity(typeof(FulfillmentDomain), "example/recovery-incident")]
public sealed record RecoveryIncident(string Id,
    [property: JsonPropertyName(FulfillmentDomain.PartitionField)] string Partition,
    string OrderId, string ExpiredReference, string ProposedBy, string ApprovedBy)
{
    // The partition comes from the service. Length-prefix the order so both segments can contain punctuation.
    internal static string Key(SubjectRouteValues route) =>
        $"{route["id"].Length}:{route["id"]}{route["reference"]}";

    internal static Transition<RecoveryIncident, RecoveryCommand, bool> Propose(DomainEntity<RecoveryIncident> incidents) =>
        incidents.Transition<RecoveryCommand, bool>(new("recovery/propose"), new("1"), t => t
            .CreatesFrom(new("initialize"), x => new RecoveryIncident(
                x.IncidentId, x.Site, x.OrderId, x.Reference, x.Actor, ""))
            .Requires((_, x) => x.Actor != "", (_, _) => false)
            .Return(true));

    internal static Transition<RecoveryIncident, RecoveryCommand, bool> Approve(DomainEntity<RecoveryIncident> incidents) =>
        incidents.Transition<RecoveryCommand, bool>(new("recovery/approve"), new("1"), t => t
            .Requires((row, x) => row.ApprovedBy == "" && row.ProposedBy != x.Actor, (_, _) => false)
            .Set(new("record-approver"), row => row.ApprovedBy, (_, x) => x.Actor)
            .Return(true));
}

[Process("partner/propose-recovery", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
internal sealed partial class ProposeRecovery(FulfillmentDomain domain) : ProcessModel<RecoveryCommand, PartnerAdmission>
{
    protected override async ProcessTask<PartnerAdmission> Execute(ProcessContext process, RecoveryCommand input)
    {
        var reservation = await process.PointRead(domain.PartnerReservations, input.OrderId);
        if (reservation.Entity == null) return PartnerAdmission.UnknownOrder;
        var prior = await process.PointRead(domain.Incidents, input.IncidentId);
        if (prior.Entity != null)
        {
            if (prior.Entity.ProposedBy == input.Actor) return PartnerAdmission.Accepted;
            return PartnerAdmission.Conflict;
        }
        if (reservation.Entity.RecoveryState != PartnerRecoveryState.NeedsReview ||
            reservation.Entity.Reference != input.Reference) return PartnerAdmission.Conflict;
        var proposed = await process.Transition(domain.Propose, input.IncidentId, input);
        return PartnerAdmission.Accepted;
    }
}

[Process("partner/approve-recovery", "1", AtomicIsolation = ProcessIsolation.ReadCommitted)]
internal sealed partial class ApproveRecovery(FulfillmentDomain domain) : ProcessModel<RecoveryCommand, PartnerAdmission>
{
    protected override async ProcessTask<PartnerAdmission> Execute(ProcessContext process, RecoveryCommand input)
    {
        var reservation = await process.PointRead(domain.PartnerReservations, input.OrderId);
        if (reservation.Entity == null) return PartnerAdmission.UnknownOrder;
        var prior = await process.PointRead(domain.Incidents, input.IncidentId);
        if (prior.Entity == null) return PartnerAdmission.Conflict;
        if (prior.Entity.ProposedBy == input.Actor) return PartnerAdmission.Forbidden;
        if (prior.Entity.ApprovedBy == input.Actor) return PartnerAdmission.Accepted;
        if (prior.Entity.ApprovedBy != "" || reservation.Entity.RecoveryState != PartnerRecoveryState.NeedsReview ||
            reservation.Entity.Reference != input.Reference) return PartnerAdmission.Conflict;

        // Only first acceptance needs the proposer's current grant. Both transitions commit together.
        var approved = await process.Transition(domain.Approve, input.IncidentId, input);
        var pending = await process.Transition(domain.StartRecovery, input.OrderId, input);
        return PartnerAdmission.Accepted;
    }
}

using System.Text.Json;
using Cohesive.Execution;
using Fulfillment.Application;

// Read the public model once at setup so the two independently compiled hosts can be compared.
var domain = new FulfillmentDomain();
var commands = domain.OrderTransitions;
var references = new[] { commands.Cancel.Reference, commands.Pack.Reference, commands.Unpack.Reference,
    commands.Submit.Reference, commands.ChangeHold.Reference, commands.Ship.Reference };

Console.WriteLine(JsonSerializer.Serialize(new
{
    revision = domain.Definition.Version,
    entities = domain.Definition.Entities.Select(entity => new { name = entity.Name.Value, shape = entity.StateShape.QualifiedId.ToString() }),
    relationships = new[] { domain.ReservationOrder.Definition, domain.ReservationItem.Definition },
    machine = Identity(domain.Orders.Definition.Machine!.Machine.Reference),
    transitions = references.Select(Identity)
}, new JsonSerializerOptions { WriteIndented = true }));

static object Identity(ExecutionDefinitionReference reference) => new
{
    id = reference.DefinitionId.Value,
    revision = reference.RevisionId.Value,
    fingerprint = reference.Fingerprint.Value
};

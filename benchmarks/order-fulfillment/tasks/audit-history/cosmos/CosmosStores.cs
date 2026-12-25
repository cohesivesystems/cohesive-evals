using Cohesive.Adapters.Cosmos;
using Cohesive.Storage;
using Microsoft.Azure.Cosmos;

namespace Fulfillment.Application;

// All three types share a container. Namespace the physical IDs independently of the business IDs.
sealed class CosmosStores(FulfillmentDomain domain, Container container, EntityRuntime<Order> orderRuntime)
{
    static readonly EntityPartitionKeyPolicy Local = EntityPartitionKeyPolicy.Fixed(
        FulfillmentStoragePolicy.LocalPartition, FulfillmentDomain.PartitionField);

    public CosmosEntityOutboxRepository Orders { get; } = new(orderRuntime, container,
        partitionKeyPolicy: Local, itemIdSelector: row => "order-" + row.EntityId.Value);
    public CosmosEntityOutboxRepository Inventory { get; } = new(domain.Inventory.Definition, container,
        partitionKeyPolicy: Local, itemIdSelector: row => "stock-" + row.EntityId.Value, identityField: "sku");
    public CosmosEntityOutboxRepository Reservations { get; } = new(domain.Reservations.Definition, container,
        partitionKeyPolicy: Local, itemIdSelector: row => "reservation-" + row.EntityId.Value);
}

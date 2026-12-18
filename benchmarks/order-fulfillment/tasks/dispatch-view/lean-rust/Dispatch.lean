import Examples.Shipping

/-! Publish one shippable quantity per current order on the partial-release branch. -/
namespace Dispatch
open Cohesive Cohesive.Portable Cohesive.Storage Cohesive.Infra Pilot
open scoped Cohesive.Entity

def shippable := query Purchase "orders/shippable" 1 {
  select {
    orderId := entity.id
    quantity :=
      if entity.status == .packed then
        if entity.held then entity.released else entity.remaining
      else 0
  }
}

/-- Both deployments share the projection, route, authority and table. -/
def deployment (policy : Maintenance) : Deployment :=
  let published := materialize shippable {
    key := orderId
    maintenance := policy
  }
  let dispatchApi : Api := {
    name := "dispatch"
    endpoints := [.get "shippable" "/orders/{id}/shippable" published]
  }
  let dispatchStore := storeView published (.postgres Benchmark.database) {
    table := "order_shippable"
    columns := { orderId := "order_id" }
  }
  let dispatchService : Application := { Pilot.service with
    apis := Pilot.service.apis ++ [dispatchApi] }
  realize dispatchService { Pilot.deployment.infrastructure with
    materializations := [dispatchStore] }

end Dispatch

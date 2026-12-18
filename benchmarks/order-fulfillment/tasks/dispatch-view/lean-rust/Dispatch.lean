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

def published := materialize shippable {
  key := orderId
  maintenance := .transactional
}

def dispatchApi : Api where
  name := "dispatch"
  endpoints := [.get "shippable" "/orders/{id}/shippable" published]

def dispatchStore := storeView published (.postgres Benchmark.database) {
  table := "order_shippable"
  columns := { orderId := "order_id" }
}

def dispatchService : Application := { Pilot.service with
  apis := Pilot.service.apis ++ [dispatchApi] }

def deployment := realize dispatchService { Pilot.deployment.infrastructure with
  materializations := [dispatchStore] }

#eval deployment.exportVerified
end Dispatch

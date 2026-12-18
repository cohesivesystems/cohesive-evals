import Examples.Shipping

/-! Publish one shippable quantity per current order on the partial-release branch. -/
namespace Dispatch
open Cohesive Cohesive.Infra Pilot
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
  table := "order_shippable"
  key := "orderId"
  keyColumn := "order_id"
  maintenance := .transactional
  path := "/orders/{id}/shippable"
}

def deployment := { Pilot.deployment with
  infrastructure := { Pilot.deployment.infrastructure with publication? := some published } }

#eval deployment.exportVerified
end Dispatch

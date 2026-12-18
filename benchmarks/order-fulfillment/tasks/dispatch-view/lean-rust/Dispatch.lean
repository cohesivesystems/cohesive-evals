import Examples.Shipping

/-! Publish one shippable quantity per current order on the partial-release branch. -/
namespace Dispatch
open Cohesive Cohesive.Storage Cohesive.Infra Pilot
open scoped Cohesive.ExpressionSyntax Cohesive.TransitionSyntax

def shippable : KeyedMeasure Purchase where
  id := "orders/shippable"
  revision := 1
  source := location%
  cases := [
    (transitionExpr% entity.status == .packed && entity.held == true,
      transitionExpr% entity.released),
    (transitionExpr% entity.status == .packed, transitionExpr% entity.remaining)]
  otherwise := .lit 0

def published := publishInTransaction shippable
  (table := "order_shippable") (keyColumn := "order_id")
  (value := "quantity") (key := "orderId") (path := "/orders/{id}/shippable")

def deployment := { Pilot.deployment with
  infrastructure := { Pilot.deployment.infrastructure with publication? := some published } }

#eval deployment.exportVerified
end Dispatch

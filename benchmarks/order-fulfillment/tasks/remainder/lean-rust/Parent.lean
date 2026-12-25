import Examples.Shared.LocalInfra

/-! Pre-cancellation order schema for the partial-release checkpoint. -/
namespace Pilot
open Cohesive Cohesive.Portable
open scoped Cohesive.Entity Cohesive.ExpressionSyntax Cohesive.TransitionSyntax

def Status := enum "orders/status" 2 {
  draft => "Draft", submitted => "Submitted", packed => "Packed",
  shipped => "Shipped", cancelled => "Cancelled", cancelling => "Cancelling"
}

def Purchase := entitySchema "example/order" 6 {
  id : text, partition : text, status : enumeration Status, held : flag,
  remaining : integer, released : integer
} identifiedBy id partitionedBy partition

def shipping := query Purchase "orders/shipping" 2 {
  select { id := entity.id, status := entity.status, held := entity.held,
           remaining := entity.remaining, released := entity.released }
}

def invariantForOrder : Expr Purchase.schema.shape .nil flag :=
  transitionExpr% 0 <= entity.released && entity.released <= entity.remaining &&
    (entity.held == true || entity.released == 0) &&
    ((entity.remaining == 0) == (entity.status == .shipped))

def extraCommands : List (Command.Packed (.declared Purchase)) := []

def application : Application where
  id := "eval/fulfillment"
  revision := 6
  partition := "local"
  repository := .durableReceipts
  apis := []

end Pilot

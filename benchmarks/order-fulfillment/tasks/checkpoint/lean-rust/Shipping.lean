import Cohesive.Portable
import Examples.Shared.Order

/-! Commands for the starting shipping lifecycle. The hold survives unpacking.
Only the last successful shipment can leave zero units. -/
open Cohesive Cohesive.Portable
open scoped Cohesive.ExpressionSyntax Cohesive.TransitionSyntax

def ShippingResult := enum "orders/shipping-result" 1 {
  accepted => "Accepted", notPackable => "OrderNotPackable",
  notUnpackable => "OrderNotUnpackable", notPacked => "NotPacked",
  notShippable => "NotShippable", notCancellable => "OrderNotCancellable"
}

def cancelOrder : Transition Order Shape.nil ShippingResult :=
  transition "orders/cancel" 1 fun order _ => do
    require order.status == .draft || order.status == .cancelled else .notCancellable
    set status := .cancelled
    return .accepted

def packOrder : Transition Order Shape.nil ShippingResult :=
  transition "orders/pack" 1 fun order _ => do
    require order.status == .submitted || order.status == .packed else .notPackable
    set status := .packed
    return .accepted

def unpackOrder : Transition Order Shape.nil ShippingResult :=
  transition "orders/unpack" 1 fun order _ => do
    require order.status == .submitted || order.status == .packed else .notUnpackable
    set status := .submitted
    return .accepted

def HoldSetting := shape { held : flag }

def changeHold : Transition Order HoldSetting ShippingResult :=
  transition "orders/change-hold" 1 fun order input => do
    require order.status == .packed else .notPacked
    set held := input.held
    return .accepted

def Shipment := shape { quantity : integer }

def shipOrder : Transition Order Shipment ShippingResult :=
  transition "orders/ship" 1 fun order input => do
    require order.status == .packed && order.held == false else .notShippable
    require 1 <= input.quantity && input.quantity <= order.remaining else .notShippable
    set remaining := order.remaining - input.quantity
    if input.quantity == order.remaining then {
      set status := .shipped
      return .accepted
    } else {
      return .accepted
    }

def shippingState := query Order "orders/shipping" 1 {
  select { id := entity.id, status := entity.status, held := entity.held, remaining := entity.remaining }
}

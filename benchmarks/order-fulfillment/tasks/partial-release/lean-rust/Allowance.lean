import Examples.Shared.Order
import Cohesive.Portable

/-! A grant authorizes part of the held remainder without clearing the hold.
The state invariant ties the outstanding allowance to the remaining units. -/
open Cohesive Cohesive.Portable
open scoped Cohesive.ExpressionSyntax Cohesive.TransitionSyntax

def Shipment := shape { quantity : integer }

def GrantResult := enum "orders/release-result" 1 {
  granted => "Granted",
  invalid => "orders.release.InvalidQuantity",
  notHeld => "orders.release.NotHeld",
  exceeds => "orders.release.ExceedsHeldQuantity",
  notPacked => "orders.release.NotPacked"
}

def grant : Transition Order Shipment GrantResult :=
  transition "orders/release-quantity" 1 fun order input => do
    require 1 <= input.quantity else .invalid
    require order.held == true else .notHeld
    require input.quantity <= order.remaining - order.released else .exceeds
    require order.status == .packed else .notPacked
    set released := order.released + input.quantity
    return .granted

def ShipResult := enum "orders/ship-result" 1 {
  shipped => "Shipped",
  invalid => "orders.ship.InvalidQuantity",
  held => "orders.ship.Held",
  notShippable => "orders.ship.NotShippable"
}

def shipOrder : Transition Order Shipment ShipResult :=
  transition "orders/ship" 2 fun order input => do
    require 1 <= input.quantity else .invalid
    require order.held == false || input.quantity <= order.released else .held
    require order.status == .packed && input.quantity <= order.remaining else .notShippable
    set remaining := order.remaining - input.quantity
    if input.quantity == order.remaining then {
      set released := 0
      set status := .shipped
      return .shipped
    } else {
      if order.held == true then {
        set released := order.released - input.quantity
        return .shipped
      } else {
        return .shipped
      }
    }

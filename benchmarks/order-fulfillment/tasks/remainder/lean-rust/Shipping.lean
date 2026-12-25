import Examples.EvalOrder

/-! Shared lifecycle and order views on both sides of the upgrade.
The binding module selects the order schema and the new cancellation operations. -/
namespace Pilot
open Cohesive Cohesive.Portable Cohesive.Infra Cohesive.Storage
open scoped Cohesive.Entity Cohesive.ExpressionSyntax Cohesive.TransitionSyntax

def submitOrder : Transition Purchase Shape.nil SubmissionResult :=
  transition "orders/submit" 1 fun order _ => do
    require order.status == .draft else .notDraft
    set status := .submitted
    return .submitted

def ShippingResult := enum "orders/shipping-result" 1 {
  accepted => "Accepted", notPackable => "OrderNotPackable",
  notUnpackable => "OrderNotUnpackable", notPacked => "NotPacked",
  notShippable => "NotShippable", notCancellable => "OrderNotCancellable"
}

def cancelOrder : Transition Purchase Shape.nil ShippingResult :=
  transition "orders/cancel-draft" 1 fun order _ => do
    require order.status == .draft || order.status == .cancelled else .notCancellable
    set status := .cancelled
    return .accepted

def packOrder : Transition Purchase Shape.nil ShippingResult :=
  transition "orders/pack" 1 fun order _ => do
    require order.status == .submitted || order.status == .packed else .notPackable
    set status := .packed
    return .accepted

def unpackOrder : Transition Purchase Shape.nil ShippingResult :=
  transition "orders/unpack" 1 fun order _ => do
    require order.status == .submitted || order.status == .packed else .notUnpackable
    set status := .submitted
    return .accepted

def HoldSetting := shape { held : flag }

def changeHold : Transition Purchase HoldSetting ShippingResult :=
  transition "orders/change-hold" 2 fun order input => do
    require order.status == .packed else .notPacked
    set held := input.held
    set released := 0
    return .accepted

def Shipment := shape { quantity : integer }

def GrantResult := enum "orders/release-result" 1 {
  granted => "Granted",
  invalid => "orders.release.InvalidQuantity",
  notHeld => "orders.release.NotHeld",
  exceeds => "orders.release.ExceedsHeldQuantity",
  notPacked => "orders.release.NotPacked"
}

def grant : Transition Purchase Shipment GrantResult :=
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

def shipOrder : Transition Purchase Shipment ShipResult :=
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

def state := query Purchase "orders/summary" 3 {
  select { id := entity.id, status := entity.status }
}

def purchases := entityModule Purchase {
  invariant := invariantForOrder
  concurrency := .serialized
  transitions := List.append extraCommands
    [submitOrder, cancelOrder, packOrder, unpackOrder, changeHold, grant, shipOrder]
  queries := [state, shipping] }

def lines := entityModule Reservation {
  references { orderId → Purchase, sku → InventoryItem }
  invariant := 1 <= entity.quantity && entity.quantity <= maxUnits
  transitions := [Benchmark.recordLine]
  queries := [Benchmark.byId]
  creates := [Benchmark.initial]
}

open scoped Cohesive.RelationSyntax

def sources := catalog [Reservation, InventoryItem, Purchase]

def items := relation sources fun p : Benchmark.Key => {
  from r in Reservation where r.orderId == p.orderId
  leftJoin i in InventoryItem on r.sku == i.sku
  select { id := r.id, sku := r.sku, quantity := r.quantity }
  optional stock { available := i.available }
}

def detailsPlan := relation sources fun p : Benchmark.Key => {
  from o in Purchase where o.id == p.orderId
  with reservations := collect items { orderId := o.id }
  select { id := o.id, status := o.status, reservations := o.reservations }
}

def details := CatalogQuery.mk "fulfillment/details" 2 location% detailsPlan

def orderDetails := view details fun order => {
  id := order.id
  status := order.status
  reservations := for line in order.reservations orderBy line.id =>
    Benchmark.reservationLine "id" line
}

def codes : ClosedResponses ShippingResult :=
  respond { accepted => 200, notPackable => 409, notUnpackable => 409,
            notPacked => 409, notShippable => 409, notCancellable => 409 }

def api : Api where
  name := "orders"
  endpoints := [
    .get "order" "/orders/{id}" state,
    .get "shipping" "/orders/{id}/shipping" shipping,
    .get "details" "/orders/{id}/details" (.view orderDetails),
    .get "stock" "/inventory/{id}" stockSummary,
    .post "submit" "/orders/{id}/submit" (.action submitOrder (.fixed ()) state)
      (respond { submitted => 200, notDraft => 409 }),
    .post "cancel" "/orders/{id}/cancel" (.action cancelOrder (.fixed ()) state) codes,
    .post "pack" "/orders/{id}/pack" (.action packOrder (.fixed ()) state) codes,
    .post "unpack" "/orders/{id}/unpack" (.action unpackOrder (.fixed ()) state) codes,
    .post "hold" "/orders/{id}/hold" (.action changeHold (.fixed row{ held := true }) shipping) codes,
    .post "release" "/orders/{id}/release" (.action changeHold (.fixed row{ held := false }) shipping) codes,
    .post "ship" "/orders/{id}/ship" (.action shipOrder .json shipping .problem)
      (respond { shipped => 200, invalid => 400, held => 409, notShippable => 409 }),
    .post "grant" "/orders/{id}/release-quantity" (.action grant .json shipping .problem)
      (respond { granted => 200, invalid => 400, notHeld => 409, exceeds => 409, notPacked => 409 }) ]

def service : Application := { application with
  entities := [purchases, Benchmark.inventory, lines]
  queries := List.append application.queries [details]
  apis := api :: application.apis }

def deployment := realize service { Benchmark.localInfra with
  entities := .keyedTransactions
  imports := dataImport {
    sources {
      orders : collection (importShape Purchase)
      inventory : collection (importShape InventoryItem)
      reservations : collection (importShape Reservation)
    }
    seed Purchase from orders
    seed InventoryItem from inventory
    seed Reservation from reservations
  } }

#eval deployment.exportVerified
end Pilot

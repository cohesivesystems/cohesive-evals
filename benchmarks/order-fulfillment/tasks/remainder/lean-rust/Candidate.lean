import Examples.Remainder

/-! Bind the SDK's cancellation workflow and balance query without altering either. -/
namespace Pilot
open Cohesive Cohesive.Portable Remainder

abbrev Purchase := Remainder.Purchase

abbrev shipping := Remainder.summary

def invariantForOrder := Remainder.orders.invariant
def extraCommands : List (Command.Packed (.declared Purchase)) := [Remainder.cancel]

def application : Application where
  id := "eval/fulfillment"
  revision := 7
  partition := "local"
  repository := .durableReceipts
  queries := [reservations, balance]
  workflows := [cancelRemainder, lookupBalance]
  apis := [{ name := "remainder", endpoints := [
    .post "cancelRemainder" "/orders/{id}/cancel-remainder" (.transaction cancelRemainder balance)
      (respond { ok => 200, missing => 404, conflict => 409 }),
    .get "balance" "/orders/{id}/reservation-balance" (.transaction lookupBalance balance)
      (respond { found => 200, missing => 404 }) ] }]

end Pilot

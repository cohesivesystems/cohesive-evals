import Examples.Shared.Store

/-! Export only the orders module to the in-memory command interpreter.
Its host-lifetime receipts cannot realize the durable fulfillment workflow. -/
open Cohesive.Portable

def offline : Application where
  id := "fulfillment/lifecycle"
  revision := 1
  partition := "local"
  repository := .atomicReceipts
  entities := [orders]
  apis := [{ endpoints := orderEndpoints }]

def main : IO Unit := offline.exportVerified

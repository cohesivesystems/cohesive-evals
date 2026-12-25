import Examples.Shared.LocalInfra

/-! Expose the existing G0 transition to the direct command driver. Keep the
same capable deployment in both arms so only inventory concurrency changes. -/
open Cohesive Cohesive.Portable Cohesive.Infra Benchmark

def reservationBenchmark (policy : Concurrency) :=
  let app : Application := { service with
    id := "benchmark/reserve"
    revision := 1
    entities := [orders, { inventory with concurrency := policy }, reservations]
    endpoints := service.endpoints ++ [.jsonLines "reserve" takeStock] }
  realize app { localInfra with id := "benchmark/postgres", entities := .keyedTransactions }

#guard (reservationBenchmark .optimistic).diagnostics.isEmpty
#guard (reservationBenchmark .serialized).diagnostics.isEmpty

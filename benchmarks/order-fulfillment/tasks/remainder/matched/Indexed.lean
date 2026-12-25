import Examples.Shipping

/-! Same fulfillment program, with one operator-owned access path. -/
open Cohesive Cohesive.Infra Cohesive.Portable
open scoped Cohesive.ExpressionSyntax

def indexed := realize Pilot.service { Pilot.deployment.infrastructure with
  placements := [store Reservation (.postgres Benchmark.database) (indexes := [path% orderId])] }

#eval indexed.exportVerified

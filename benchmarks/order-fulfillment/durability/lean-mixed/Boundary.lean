import Examples.Mixed

/-! Entity receipts survive a host restart. Neither the host-local queue nor
a PostgreSQL-only journal discharges recovery for a remote inventory write. -/
open Benchmark Cohesive.Infra

#guard mixed.diagnostics.isEmpty
#guard (realize durableService mixed.infrastructure).diagnostics ==
  [.workflowDurabilityUnavailable ⟨durableFulfill.id, durableFulfill.revision⟩]
#guard (realize durableService { mixed.infrastructure with
    processes := .postgres database
    admission := { capacity := 1000 } }).diagnostics == [.schedulerUnavailable]

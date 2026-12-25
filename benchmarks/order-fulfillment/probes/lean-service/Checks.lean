import Orders.Web

/-! Two small claims about the actual application. Neither theorem models
transport parsing, transaction publication or worker scheduling. -/
namespace Orders
open Lanes.Http

/-- Successful debit preserves nonnegative stock. Adding the same quantity
back without an intervening write restores the original amount. -/
theorem debit_sound {available quantity remaining : Int64}
    (h : debit available quantity = .ok remaining) :
    0 ≤ remaining ∧ remaining + quantity = available := by
  unfold debit at h
  split at h
  · contradiction
  split at h
  · contradiction
  cases h
  refine ⟨Int64.sub_nonneg_of_le ?_ ?_, Int64.sub_add_cancel _ _⟩
  all_goals
    simp only [Int64.le_iff_toInt_le, Int64.lt_iff_toInt_lt] at *
    omega

/-- A polling link printed for an admitted slug recovers that same slug,
given the router's decoded method and path. -/
theorem result_link (id : Slug) (req : Request)
    (hm : req.method = resultRoute.method) (hp : req.path = resultRoute.path.print id) :
    resultRoute.match? req = some (id, resultRoute.query.parse req.query) :=
  resultRoute.match?_link id req hm hp

end Orders

/-- info: 'Orders.debit_sound' depends on axioms: [propext, Classical.choice, Quot.sound] -/
#guard_msgs in #print axioms Orders.debit_sound
/-- info: 'Orders.result_link' depends on axioms: [propext, Classical.choice, Quot.sound] -/
#guard_msgs in #print axioms Orders.result_link

import Lanes

/-! G0 domain. A command is one transaction. A fulfillment is a sequence
of commands, each with its own receipt, including compensation. -/
namespace Orders
open Lanes Lanes.Db
open Lanes.Db.DbM (freshId abort)

lanes_data inductive Status where
  | Draft
  | Submitted
  deriving DecidableEq, Repr, Hashable, Scalar, TagName, ToJson, FromJson

lanes_data structure Order where
  id : String
  status : Status
  deriving DecidableEq, Repr, Hashable, ToJson, FromJson
  table orders key id

lanes_data structure Stock where
  sku : String
  available : Int64
  deriving DecidableEq, Repr, Hashable, ToJson, FromJson
  table inventory key sku

lanes_data structure Line where
  id : String
  orderId : String
  sku : String
  quantity : Int64
  deriving DecidableEq, Repr, Hashable, ToJson, FromJson
  table reservations key id
  index reservations_by_order on orderId

lanes_data structure Receipt where
  occurrence : String
  subject : String
  step : String
  deriving DecidableEq, Repr, Hashable
  table receipts key occurrence

lanes_data schema Store where
  orders
  inventory
  reservations
  receipts

lanes_data structure Intent where
  requestId : String
  orderId : String
  sku : String
  quantity : Int64
  deriving DecidableEq, Repr, ToJson, FromJson

lanes_data structure Seed where
  orders : List Order
  inventory : List Stock
  reservations : List Line
  deriving FromJson, ToJson

def maxQuantity : Int64 := 2147483647

/-- Unicode White_Space as used by the conventional arm's IsNullOrWhiteSpace.
Do not normalize keys that contain at least one visible character. -/
private def blank (c : Char) : Bool :=
  let n := c.toNat
  (9 <= n && n <= 13) || (0x2000 <= n && n <= 0x200a) ||
    [32, 0x85, 0xa0, 0x1680, 0x2028, 0x2029, 0x202f, 0x205f, 0x3000].contains n

def validKey (key : String) : Bool :=
  !key.all blank && !key.contains '\x00'

def Intent.valid (r : Intent) : Bool :=
  [r.orderId, r.sku, r.requestId].all validKey &&
    -2147483648 <= r.quantity && r.quantity <= maxQuantity

inductive Fault where
  | duplicate | invalid | broken
  deriving Repr, DecidableEq

abbrev Write := TxnM Store Fault
abbrev Read := QueryM Store Fault

/-- A duplicate occurrence must roll back the whole step. -/
private def record (op key step : String) : Write Unit := do
  unless ← Store.receiptsRef.insert ⟨op ++ "/" ++ step, key, step⟩ do abort .duplicate

def draft : Write Order := do
  let key := "draft-" ++ toString (← freshId)
  let order : Order := ⟨key, .Draft⟩
  unless ← Store.ordersRef.insert order do abort .duplicate
  record key key "create"
  return order

inductive Submission where
  | missing | already | applied (order : Order)

def submit (op : Option String) (key : String) : Write Submission := do
  let some row ← Store.ordersRef.get key | return .missing
  if row.status != .Draft then return .already
  let next := {row with status := .Submitted}
  Store.ordersRef.replace_ next
  let id ← match op with
    | some id => pure id
    | none => pure ("direct-" ++ toString (← freshId))
  record id key "submit"
  return .applied next

/-- The order of checks here is observable on malformed domain requests. -/
inductive Decision where
  | OrderMissing | ReservationConflict | InventoryMissing | InvalidQuantity
  | InsufficientStock | OrderRejected | ReservedAndSubmitted
  deriving Repr, DecidableEq

/-- The only arithmetic allowed when acquiring inventory. -/
def debit (available quantity : Int64) : Except Decision Int64 :=
  if quantity <= 0 then .error .InvalidQuantity
  else if available < quantity then .error .InsufficientStock
  else .ok (available - quantity)

def reserve (op : String) (r : Intent) : Write (Option Decision) := do
  let some order ← Store.ordersRef.get r.orderId | return some .OrderMissing
  if let some prior ← Store.reservationsRef.get r.orderId then
    if prior.orderId == r.orderId && prior.sku == r.sku && prior.quantity == r.quantity &&
        order.status == .Submitted then return some .ReservedAndSubmitted
    return some .ReservationConflict
  let some item ← Store.inventoryRef.get r.sku | return some .InventoryMissing
  match debit item.available r.quantity with
  | .error reason => return some reason
  | .ok remaining =>
    Store.inventoryRef.replace_ {item with available := remaining}
    record op r.sku "reserve"
    return none

def release (op : String) (r : Intent) : Write Unit := do
  let some item ← Store.inventoryRef.get r.sku | abort .broken
  unless 0 < r.quantity && item.available <= maxQuantity - r.quantity do abort .broken
  Store.inventoryRef.replace_ {item with available := item.available + r.quantity}
  record op r.sku "release"

def save (op : String) (r : Intent) : Write Unit := do
  unless ← Store.reservationsRef.insert ⟨r.orderId, r.orderId, r.sku, r.quantity⟩ do
    abort .duplicate
  record op r.orderId "reservation"

/-- Seed chunks are private to the offline setup command. -/
def populate (rows : Seed) : Write Unit := do
  for row in rows.orders do
    unless ← Store.ordersRef.insert row do abort .duplicate
  for row in rows.inventory do
    unless ← Store.inventoryRef.insert row do abort .duplicate
  for row in rows.reservations do
    unless ← Store.reservationsRef.insert row do abort .duplicate

lanes_data inductive Cmd : Type → Type where
  | create : Cmd Order
  | submit (op : Option String) (id : String) : Cmd Submission
  | reserve (op : String) (r : Intent) : Cmd (Option Decision)
  | release (op : String) (r : Intent) : Cmd Unit
  | save (op : String) (r : Intent) : Cmd Unit
  | seed (batch : Seed) : Cmd Unit
  deriving CmdKind

def commands : CmdHandler Store Fault Cmd where
  run
    | .create => draft
    | .submit op key => submit op key
    | .reserve op r => reserve op r
    | .release op r => release op r
    | .save op r => save op r
    | .seed rows => populate rows

end Orders

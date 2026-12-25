import Orders

/-! A read-only view is a Lanes query over a single snapshot. The two G0
wire projections use independent limits on the final encoded representation. -/
namespace Orders
open Lanes Lanes.Http Lanes.Db

def err (status : Nat) (code : String) : Response :=
  .ofJson (Json.mkObj [("code", .str code)]) status

def failed : Response := err 500 "ExecutionFailed"

private def units (c : Char) : List Nat :=
  if c.toNat < 65536 then [c.toNat] else
    let n := c.toNat - 65536
    [0xd800 + n / 1024, 0xdc00 + n % 1024]

private def ordinal (id : String) := id.toList.flatMap units

private def escape16 (s : String) (n : Nat) : String :=
  [4096, 256, 16, 1].foldl (fun out k => out.push (Nat.digitChar (n / k % 16)).toUpper) (s ++ "\\u")

/-- Apply the additional escapes of the .NET web encoder to compact JSON.
A quote already escaped by the JSON printer is data, never a delimiter. -/
def web (doc : Json) : String := Id.run do
  let raw := doc.compress
  let mut out := ""
  let mut escaped := false
  for c in raw do
    if escaped then
      out := if c == '"' then escape16 out 34 else (out.push '\\').push c
      escaped := false
    else if c == '\\' then escaped := true
    else if c.toNat >= 127 || "&'+<>\x60".contains c then out := (units c).foldl escape16 out
    else out := out.push c
  return out

inductive View where
  | details | availability
  deriving DecidableEq

def view (key : String) (kind : View) : Read Response := do
  let some order ← Store.ordersRef.get key | return .empty 404
  let tooLarge := err 422 "ReadResultTooLarge"
  let rows ← Store.reservationsRef.scanWhere (reservations.col.orderId.eq key) .pk 1001
  if rows.length > 1000 then return tooLarge
  let keys := (Std.HashSet.ofList (rows.map (·.sku))).toList
  -- Bound each IN query, including the case of 1,000 different SKUs.
  let first ← Store.inventoryRef.getMany (keys.take 512)
  let rest ← if keys.length > 512 then Store.inventoryRef.getMany (keys.drop 512) else pure []
  let stock := Std.HashMap.ofList ((first ++ rest).map fun item => (item.sku, item.available))
  let sorted := rows.mergeSort (fun x y => compare (ordinal x.id) (ordinal y.id) != .gt)
  let label := if kind == .details then "id" else "reservationId"
  let mut lines := #[]
  for row in sorted do
    let some n := stock[row.sku]? | return failed
    lines := lines.push <| Json.mkObj [(label, .str row.id), ("sku", .str row.sku),
      ("quantity", toJson row.quantity), ("availableStock", toJson n)]
  let body := web <| match kind with
    | .details => Json.mkObj [("id", .str order.id), ("status", toJson order.status),
                              ("reservations", .arr lines)]
    | .availability => .arr lines
  return if body.utf8ByteSize > 1000000 then tooLarge else .json body

/-- The host-lifetime queue is an explicit port. The GET route only looks up results. -/
inductive QueueCall where
  | admit (request : Intent)
  | poll (key : String)

def resultRoute : Route Slug := .get ("fulfillment" /> "results" /> .slug)

abbrev Handler := HandlerM.Of Store Fault Cmd QueueCall Response
abbrev Reader := ReadHandlerM.Of Store Fault QueueCall Response

private def point {α : Type} [ToJson α] (q : Read (Option α)) : Reader Response := do
  match ← HandlerM.query q with
  | .ok (some row) => return .ofJson row
  | .ok none => return .empty 404
  | .error _ => return failed

private def readView (key : String) (v : View) : Reader Response := do
  return (← HandlerM.query (view key v)).toOption.getD failed

private def createRoute : Handler Response := do
  match ← HandlerM.cmd Cmd.create with
  | .ok row => return .ofJson (Json.mkObj [("id", .str row.id)]) 201
  | .error _ => return failed

private def direct (key : String) : Handler Response := do
  match ← HandlerM.cmd (Cmd.submit none key) with
  | .ok (.applied row) => return .ofJson row
  | .ok .already => return err 409 "OrderNotDraft"
  | .ok .missing => return .empty 404
  | .error _ => return failed

private def send {C : Type → Type} (request : QueueCall) :
    HandlerM.Of Store Fault C QueueCall Response Response := do
  match ← HandlerM.call request 1000 with
  | .answer result => return result
  | _ => return .empty 503

private def admit (req : Request) : Handler Response := do
  let invalid := err 400 "InvalidRequest"
  let .ok r := req.decodeJson (α := Intent) | return invalid
  if !r.valid then return invalid
  send (.admit r)

def routes : SubRouter Store Fault Cmd Unit Unit QueueCall Response where
  name := "fulfillment"
  defaultPolicy := some (.api)
  formatError := fun _ st _ => .empty st
  endpoints := [
    .write "draft" (.post (.seg "orders")) .anon fun _ => createRoute,
    .read "order" (.get ("orders" /> .slug)) .anon fun r => point (Store.ordersRef.get r.captures.text),
    .write "submit" (.post ("orders" /> .slug </ "submit")) .anon fun r => direct r.captures.text,
    .read "inventory" (.get ("inventory" /> .slug)) .anon fun r =>
      point (Store.inventoryRef.get r.captures.text),
    .read "details" (.get ("orders" /> .slug </ "details")) .anon fun r => readView r.captures.text .details,
    .read "availability" (.get ("orders" /> .slug </ "availability")) .anon fun r =>
      readView r.captures.text .availability,
    .write "admit" (.post (.seg "fulfillment")) .anon fun r => admit r.request,
    .read "result" resultRoute .anon fun r => send (.poll r.captures.text)]

end Orders

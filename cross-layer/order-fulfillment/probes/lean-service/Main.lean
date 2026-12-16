import Orders.Web
import Lanes.Services.Postgres
import Std.Sync.Channel

/-! One local PostgreSQL service. Both the HTTP runtime and the one
host-lifetime worker use the same sealed Lanes command catalogue. -/
open Lanes Orders

abbrev Client := App.StoreHandle Store Fault Cmd

/-- Database faults, including an unknown commit, terminate this occurrence.
The worker never retries an ambiguous transaction. -/
def step (db : Client) (cmd : Cmd α) : IO α := do
  match ← db.command cmd with
  | .ok value => return value
  | .aborted _ => throw (IO.userError "transaction aborted")
  | .unknown _ => throw (IO.userError "unknown transaction outcome")
  | .failed _ => throw (IO.userError "transaction failed")

/-- Reserve, submit, then record or compensate. The interpreter supplied
by the worker commits each step independently. -/
def fulfill [Monad m] (run : {α : Type} → Cmd α → m α)
    (op : String) (r : Intent) : m Decision := do
  if let some done ← run (.reserve op r) then return done
  match ← run (.submit (some op) r.orderId) with
  | .applied _ =>
    run (.save op r)
    return .ReservedAndSubmitted
  | .already | .missing =>
    run (.release op r)
    return .OrderRejected

def decisionName : Decision → String
  | .OrderMissing => "OrderMissing"
  | .ReservationConflict => "ReservationConflict"
  | .InventoryMissing => "InventoryMissing"
  | .InvalidQuantity => "InvalidQuantity"
  | .InsufficientStock => "InsufficientStock"
  | .OrderRejected => "OrderRejected"
  | .ReservedAndSubmitted => "ReservedAndSubmitted"

def completed (d : Decision) : Http.Response :=
  let status := if d == .ReservedAndSubmitted then "Submitted" else "Rejected"
  .ofJson (Json.mkObj [("status", .str status), ("outcome", .str (decisionName d))])

structure Entry where
  intent : Intent
  id : Http.Slug
  result : Http.Response := .empty 202

structure Book where
  byRequest : Std.HashMap String String := {}
  entries : Std.HashMap String Entry := {}

/-- Retention and admission have one shared bound for this process lifetime. -/
def capacity := 1000

structure Queue where
  session : String
  state : Std.Mutex Book
  work : Std.CloseableChannel.Sync Entry

def accepted (e : Entry) : Http.Response :=
  .ofJson (Json.mkObj [("operationId", .str e.id.text), ("resultUrl", .str (resultRoute.link e.id))]) 202

/-- Check identity first, even when full. Admission is published under the
same lock as the channel send. No database operation holds the lock. -/
def Queue.dispatch (queue : Queue) (call : QueueCall) : IO Http.Response :=
  queue.state.atomically do
    let b ← get
    match call with
    | .poll key => return (b.entries[key]?.map (·.result)).getD (.empty 404)
    | .admit r =>
      if let some prior := b.byRequest[r.requestId]? then
        let some e := b.entries[prior]? | return failed
        return if e.intent == r then accepted e else err 409 "RequestIdentityConflict"
      if b.entries.size >= capacity then return .empty 503
      let some id := Http.Slug.ofString? s!"{queue.session}-{b.entries.size}" | return failed
      let e : Entry := {intent := r, id}
      unless ← queue.work.trySend e do return .empty 503
      set ({ byRequest := b.byRequest.insert r.requestId id.text, entries := b.entries.insert id.text e } : Book)
      return accepted e

def Queue.process (queue : Queue) (db : Client) : IO Unit := do
  repeat
    let some e ← queue.work.recv | break
    let result ← try
      pure (completed (← fulfill (fun cmd => step db cmd) e.id.text e.intent))
    catch ex =>
      IO.eprintln s!"{e.id.text}: {ex}"
      pure failed
    queue.state.atomically do
      modify fun b => { b with entries := b.entries.insert e.id.text {e with result} }

def config (q : Queue) : App.Config Store Fault Cmd QueueCall Http.Response where
  name := "fulfillment"
  migrations := [Db.Migration.ofSchema "0001_g0" Store.schema [.createSequence "lanes_ids" 1024]]
  writes := { commands }
  stores := [Postgres.App.store]
  router := fun _ => { Http.Router.of [routes.mount] with notFound := fun _ => .empty 404 }
  call := fun call _ => return .answer (← q.dispatch call)
  server := { cores := 1 }

/-- Validate the entire seed before issuing any insert. Chunked setup is
offline only. A failed setup requires a fresh database. -/
def setup (db : Client) (file : String) : IO Unit := do
  let .ok data := Json.parseUnique (← IO.FS.readFile file) | throw (IO.userError "invalid seed JSON")
  let .ok rows := fromJson? (α := Seed) data | throw (IO.userError "invalid seed schema")
  let orders := Std.HashSet.ofList (rows.orders.map (·.id))
  let stock := Std.HashSet.ofList (rows.inventory.map (·.sku))
  unless orders.size == rows.orders.length && stock.size == rows.inventory.length &&
      (Std.HashSet.ofList (rows.reservations.map (·.id))).size == rows.reservations.length &&
      rows.orders.all (fun o => validKey o.id) &&
      rows.inventory.all (fun i => validKey i.sku && i.available >= 0 && i.available <= maxQuantity) &&
      rows.reservations.all (fun l => validKey l.id && orders.contains l.orderId &&
        stock.contains l.sku && l.quantity > 0 && l.quantity <= maxQuantity) do
    throw (IO.userError "invalid seed rows")
  let empty : Db.QueryM Store Fault Bool := do
    return (← Store.ordersRef.scanWhere .true_ .pk 1).isEmpty &&
      (← Store.inventoryRef.scanWhere .true_ .pk 1).isEmpty &&
      (← Store.reservationsRef.scanWhere .true_ .pk 1).isEmpty &&
      (← Store.receiptsRef.scanWhere .true_ .pk 1).isEmpty
  let .ok true ← db.query empty | throw (IO.userError "expected a fresh store")
  let mut todo := rows
  while !todo.orders.isEmpty || !todo.inventory.isEmpty || !todo.reservations.isEmpty do
    step db (.seed ⟨todo.orders.take 64, todo.inventory.take 64, todo.reservations.take 64⟩)
    todo := ⟨todo.orders.drop 64, todo.inventory.drop 64, todo.reservations.drop 64⟩

def main (args : List String) : IO UInt32 := do
  let queue : Queue := ⟨toString (← Lanes.Random.randomNat 16), ← Std.Mutex.new {},
                         ← Std.CloseableChannel.Sync.new (some capacity)⟩
  let app := config queue
  unless (← IO.getEnv "DATABASE_URL").any (·.startsWith "postgres") do
    throw (IO.userError "set DATABASE_URL to a dedicated PostgreSQL database")
  App.withStore app [] fun db => do
    match args with
    | ["--seed", file] =>
      unless (← IO.getEnv "FULFILLMENT_SETUP") == some "1" do throw (IO.userError "setup disabled")
      setup db file
      return 0
    | [] =>
      let worker ← IO.asTask (queue.process db) (prio := .dedicated)
      try
        App.run app ["0"]
      finally
        discard <| queue.work.close.toBaseIO
        IO.ofExcept (← IO.wait worker)
    | _ => throw (IO.userError "expected no arguments or --seed FILE")

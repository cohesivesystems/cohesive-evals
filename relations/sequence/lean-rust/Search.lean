import Cohesive

/-! Six cumulative Load Search checkpoints and their stable downstream consumer. -/
namespace Search
open Cohesive Cohesive.Portable Cohesive.Rooted
open scoped Cohesive.Entity Cohesive.ExpressionSyntax

def Load := shape { id : text, customerId : text, equipmentId : text }
def Customer := shape { id : text, name : text }
def Equipment := shape { id : text, number : text }
def TypedEquipment := shape { id : text, number : text, equipmentType : text }
def Stop := shape { id : text, loadId : text, sequence : integer }

def loads : Input Load where
  name := "loads"
  key := path% id
  nullable := [path% equipmentId]
  columns := projection fun l => { loadId := l.id }

def customers : Input Customer where
  name := "customers"
  key := path% id
  columns := projection fun c => { customerName := c.name }

def units : Input Equipment where
  name := "equipment"
  key := path% id
  columns := projection fun e => { equipmentNumber := e.number }

def typedUnits : Input TypedEquipment where
  name := "equipment"
  key := path% id
  nullable := [path% equipmentType]
  columns := projection fun e => { equipmentNumber := e.number equipmentType := e.equipmentType }

def stops : Input Stop where
  name := "stops"
  key := path% id
  columns := projection fun s => { id := s.id sequence := s.sequence }

def search (units : Input s) : Mapping Load where
  id := "load/search"
  revision := 1
  source := location%
  root := loads
  lookups := [
    { name := "Customer", via := path% customerId, input := customers },
    { name := "Equipment", via := path% equipmentId, input := units }]

def optionalEquipment := search units
def equipmentType := { search typedUnits with revision := 2, source := location% }
def orderedStops := { equipmentType with
  revision := 3
  source := location%
  children := [⟨"stops", stops, path% loadId, path% sequence⟩] }

def RegionalCustomer := shape { id : text, name : text, region : text }

def directory : Input RegionalCustomer where
  name := "customers"
  key := path% id
  nullable := [path% region]
  columns := projection fun c => { customerName := c.name }

-- Optional exact match. Region never becomes part of the public result.
def regional := { orderedStops with
  revision := 4
  source := location%
  lookups := [
    { name := "Customer", via := path% customerId, input := directory,
      whereEq? := some ("region", path% region) },
    { name := "Equipment", via := path% equipmentId, input := typedUnits }] }

def databases : Rooted.SqlitePlacement where
  consistency := .independent
  tables := [
    loads.sqlite "operations" "loads"
      [("customerId", "customer_id"), ("equipmentId", "equipment_id")] (ordinal := some "ordinal"),
    typedUnits.sqlite "operations" "equipment" [("equipmentType", "type")],
    stops.sqlite "operations" "stops" [("loadId", "load_id")],
    directory.sqlite "directory" "customers"]

def Summary := shape { loadId : text, customerName : text }
def summary : Mapping Summary where
  id := "load/summary"
  revision := 1
  source := location%
  root := {
    name := "results"
    key := path% loadId
    columns := projection fun r => { loadId := r.loadId customerName := r.customerName } }

/-- Publish the existing region lookup and page the matching loads in ordinal order. -/
def pages : Rooted.HttpPage where
  path := "/loads"
  defaultSize := 20
  maxSize := 100
  invalidQuery := ⟨400, "invalid-query"⟩
  missingRelation := ⟨422, "missing-required-relation"⟩

/-- The control changes only the response for malformed page sizes. -/
def control := { pages with invalidPageSize? := some ⟨400, "invalid-page-size"⟩ }

def LoadEdit := shape { id : text, dispatchLane : text, dispatchNote : text }

/-- Select an existing load and replace just its lane and optional dispatch note. -/
def dispatch : Rooted.Update LoadEdit where
  id := "load/dispatch"
  revision := 1
  source := location%
  edit := {
    name := "loads"
    key := path% id
    nullable := [path% dispatchNote]
    columns := projection fun e => { lane := e.dispatchLane note := e.dispatchNote } }

def exportEdit : IO Unit :=
  dispatch.exportSqlite "operations" "loads" [("note", "dispatch_note")]

end Search

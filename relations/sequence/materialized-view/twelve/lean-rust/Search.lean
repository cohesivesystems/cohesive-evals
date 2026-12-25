import Cohesive

/-! Twelve logical sources. Shared lookup prefixes are resolved once per page. -/
open Cohesive
open scoped Cohesive.RelationSyntax Cohesive.ExpressionSyntax

def Load := shape {
  id : text, reference : text, carrierId : .nullable .text,
  customerId : .nullable .text, equipmentId : .nullable .text
}
def Named := shape { id : text, name : text }
def Equipment := shape { id : text, typeId : text }
def Stop := shape { id : text, loadId : text, sequence : integer, facilityId : text }
def Detail := shape { id : text, loadId : text, name : text }
def Inputs := shape {
  loads : .collection Load, carriers : .collection Named, customers : .collection Named,
  equipment : .collection Equipment, equipmentTypes : .collection Named,
  profiles : .collection Named, preferences : .collection Named,
  stops : .collection Stop, facilities : .collection Named, shipments : .collection Detail,
  events : .collection Detail, notes : .collection Detail
}

def Visit := shape { Id : text, Sequence : integer, FacilityName : .nullable .text }
def Item := shape { Id : text, Name : text }
def Document := shape {
  Id : text, Reference : text, CarrierName : .nullable .text, CustomerName : .nullable .text,
  EquipmentType : .nullable .text, Preferences : .nullable .text, Profile : .nullable .text,
  Stops : .collection Visit, Shipments : .collection Item, Events : .collection Item, Notes : .collection Item
}

def search : Rooted.Relation Inputs Document := relation Inputs {
  from l in loads key l.id
  select {
    Id := l.id,
    Reference := l.reference,
    CarrierName := lookup optional c in carriers key c.id via l.carrierId select c.name,
    CustomerName := lookup optional c in customers key c.id via l.customerId select c.name,
    EquipmentType := lookup optional e in equipment key e.id via l.equipmentId select
      lookup optional t in equipmentTypes key t.id via e.typeId select t.name,
    Preferences := lookup optional c in customers key c.id via l.customerId select
      lookup optional p in preferences key p.id via c.id select p.name,
    Profile := lookup optional c in carriers key c.id via l.carrierId select
      lookup optional p in profiles key p.id via c.id select p.name,
    Stops := collect {
      from s in stops key s.id where s.loadId == l.id orderBy s.sequence asc
      select {
        Id := s.id, Sequence := s.sequence,
        FacilityName := lookup optional f in facilities key f.id via s.facilityId select f.name
      }
    },
    Shipments := collect {
      from s in shipments key s.id where s.loadId == l.id
      select { Id := s.id, Name := s.name }
    },
    Events := collect {
      from e in events key e.id where e.loadId == l.id
      select { Id := e.id, Name := e.name }
    },
    Notes := collect {
      from n in notes key n.id where n.loadId == l.id
      select { Id := n.id, Name := n.name }
    }
  }
}

def main : IO Unit := do
  let plan ← IO.ofExcept (search.mapping "load/search" 4 location%)
  let owner := [("loadId", "load_id")]
  let bson := [("id", "_id"), ("name", "Name")]
  plan.exportBackfill [
    search.postgres (path% loads) "ops" "loads"
      [("carrierId", "carrier_id"), ("customerId", "customer_id"), ("equipmentId", "equipment_id")],
    search.postgres (path% carriers) "ops" "carriers",
    search.postgres (path% customers) "ops" "customers",
    search.postgres (path% equipment) "ops" "equipment" [("typeId", "type_id")],
    search.postgres (path% equipmentTypes) "ops" "equipment_types",
    search.postgres (path% stops) "ops" "stops" (("facilityId", "facility_id") :: owner),
    search.postgres (path% shipments) "ops" "shipments" owner,
    search.postgres (path% events) "ops" "tracking_events" owner,
    search.postgres (path% notes) "ops" "dispatch_notes" owner
  ] (maxRoots := 100) (sourceRows := 100) (mongo := [
    search.mongo (path% facilities) "directory" "facilities" bson,
    search.mongo (path% profiles) "directory" "profiles" bson,
    search.mongo (path% preferences) "directory" "preferences" bson
  ])

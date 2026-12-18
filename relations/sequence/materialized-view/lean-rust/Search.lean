import Cohesive

/-! Materialized Load Search, stage two. One Stop survives each missing Facility. -/
open Cohesive
open scoped Cohesive.RelationSyntax Cohesive.ExpressionSyntax

def Load := shape { id : text, reference : text }
def Stop := shape { id : text, loadId : text, sequence : integer, facilityId : text }
def Facility := shape { id : text, name : text }
def Inputs := shape {
  loads : .collection Load, stops : .collection Stop, facilities : .collection Facility
}
def Item := shape { Id : text, Sequence : integer, FacilityName : .nullable .text }
def Document := shape { Id : text, Reference : text, Stops : .collection Item }

def visits : Rooted.Branch Inputs Item := nestedRelation Inputs {
  from s in stops key s.id
  select {
    Id := s.id,
    Sequence := s.sequence,
    FacilityName := lookup optional f in facilities key f.id via s.facilityId select f.name
  }
}

def search : Rooted.Relation Inputs Document := relation Inputs {
  from l in loads key l.id
  select {
    Id := l.id,
    Reference := l.reference,
    Stops := collect {
      from s of visits
      where s.loadId == l.id
      orderBy s.sequence asc
    }
  }
}

def main : IO Unit := do
  let plan ← IO.ofExcept (search.mapping "load/search" 2 location%)
  plan.exportBackfill [
    search.postgres (path% loads) "ops" "loads",
    search.postgres (path% stops) "ops" "stops" [("loadId", "load_id"), ("facilityId", "facility_id")]
  ] (maxRoots := 100) (sourceRows := 100) (mongo := [
    search.mongo (path% facilities) "directory" "facilities" [("id", "_id"), ("name", "Name")]
  ])

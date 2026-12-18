import Cohesive

/-! Materialized Load Search, stage one. Page size is counted in Loads. -/
open Cohesive
open scoped Cohesive.RelationSyntax Cohesive.ExpressionSyntax

def Load := shape { id : text, reference : text }
def Stop := shape { id : text, loadId : text, sequence : integer }
def Inputs := shape { loads : .collection Load, stops : .collection Stop }
def Item := shape { Id : text, Sequence : integer }
def Document := shape { Id : text, Reference : text, Stops : .collection Item }

def search : Rooted.Relation Inputs Document := relation Inputs {
  from l in loads key l.id
  select {
    Id := l.id,
    Reference := l.reference,
    Stops := collect {
      from s in stops key s.id
      where s.loadId == l.id
      orderBy s.sequence asc
      select { Id := s.id, Sequence := s.sequence }
    }
  }
}

def main : IO Unit := do
  let plan ← IO.ofExcept (search.mapping "load/search" 1 location%)
  plan.exportBackfill [
    search.postgres (path% loads) "ops" "loads",
    search.postgres (path% stops) "ops" "stops" [("loadId", "load_id")]
  ] (maxRoots := 100) (sourceRows := 100)

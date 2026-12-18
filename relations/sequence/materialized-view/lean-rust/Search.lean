import Cohesive

/-! Materialized Load Search, stage one. Page size is counted in Loads. -/
open Cohesive Cohesive.Portable Cohesive.Rooted
open scoped Cohesive.Entity Cohesive.ExpressionSyntax

def Load := shape { id : text, reference : text }
def Stop := shape { id : text, loadId : text, sequence : integer }

def loads : Input Load where
  name := "loads"
  key := path% id
  columns := projection fun l => { Id := l.id Reference := l.reference }

def stops : Input Stop where
  name := "stops"
  key := path% id
  columns := projection fun s => { Id := s.id Sequence := s.sequence }

def search : Mapping Load where
  id := "load/search"
  revision := 1
  source := location%
  root := loads
  lookups := []
  children := [⟨"Stops", stops, path% loadId, path% sequence⟩]

def main : IO Unit :=
  search.exportBackfill [
    loads.postgres "ops" "loads",
    stops.postgres "ops" "stops" [("loadId", "load_id")]
  ] (maxRoots := 100) (sourceRows := 100)

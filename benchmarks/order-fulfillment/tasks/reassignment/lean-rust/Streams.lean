import Examples.Shipping
import Examples.Reassignment

/-! Two image projections and two named transition publications.
This deployment uses the warehouse catalog with no search publisher. -/
namespace StreamProbe
open Cohesive Cohesive.Infra Cohesive.Portable Cohesive.Storage Picking

def relocations := changes "warehouse/relocations" 1 Assignment fun old new => {
  where old.location != new.location
  select { origin := old.location, destination := new.location }
}

def sites := materialize relocations {
  identity := .occurrence
  maintenance := .asynchronous .eventual
}

def reserved := materialize (events Benchmark.StockReserved) {
  identity := .occurrence
  maintenance := .asynchronous .eventual
}

def depleted := materialize (events Benchmark.StockDepleted from Benchmark.takeStock) {
  identity := .occurrence
  maintenance := .asynchronous .eventual
}

def stockApi : Api where
  name := "stockEvents"
  endpoints := [
    .post "take" "/inventory/{id}/take" (.action Benchmark.takeStock .json stockSummary .problem)
      (respond { reserved => 200, insufficient => 409 }),
    .get "reservations" "/reservations" reserved,
    .get "depletions" "/depletions" depleted ]

def base := Picking.extend Pilot.deployment

def standalone : Deployment :=
  realize { base.application with
    apis := stockApi :: reviewApi :: { name := "sites", endpoints := [.get "sites" "/sites" sites] } ::
      base.application.apis }
    { base.infrastructure with streamStores? := some [
      { view := depleted },
      { view := sites, control? := some "/site-control" },
      { view := reserved, control? := some "/reservation-control" },
      { view := reviews, control? := some "/review-control" }] }

#eval standalone.exportVerified
end StreamProbe

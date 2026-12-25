import Examples.Shipping
import Examples.Reassignment

/-! Two independent occurrence collections with different payloads.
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

def base := Picking.extend Pilot.deployment

def standalone : Deployment :=
  realize { base.application with
    apis := reviewApi :: { name := "sites", endpoints := [.get "sites" "/sites" sites] } ::
      base.application.apis }
    { base.infrastructure with changeStores? := some [
      { view := sites, control? := some "/site-control" },
      { view := reviews, control? := some "/review-control" }] }

#eval standalone.exportVerified
end StreamProbe
